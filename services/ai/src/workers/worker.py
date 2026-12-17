"""Deterministic single-worker lifecycle on the verified T-024B storage boundary.

The worker consumes job IDs from `stream:jobs` through the approved
`ai-workers` consumer group, claims one eligible queued job at a time, records
coarse progress, runs a deterministic side-effect-free stub, commits terminal
state atomically with raw-input deletion and capacity release, acknowledges
only after the terminal outcome is committed, and performs bounded stream
cleanup.  It never reads job records, raw input, session bindings or bucket
identifiers from Redis into application code and emits no payload logs.
"""

from __future__ import annotations

import asyncio
import contextlib
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import ValidationError

from config.settings import Settings
from schemas.jobs import JobResult
from storage.keys import validate_job_id
from storage.ttl import RESULT_HARD_CAP_SECONDS, result_ttl
from storage.worker import (
    DEFAULT_CONSUMER,
    DEFAULT_DEADLINE_SECONDS,
    DEFAULT_LEASE_SECONDS,
    STREAM_CLEANUP_MAX_ENTRIES,
    WORKER_CONCURRENCY,
    CancelOutcome,
    ClaimedJob,
    StreamCleanupResult,
    StreamDelivery,
    WorkerStore,
    WorkerUnavailable,
    validate_consumer,
    validate_result_json,
)

Clock = Callable[[], float]


@dataclass(frozen=True)
class WorkerConfig:
    """Bounded worker settings; defaults mirror T-024A's settings contract."""

    consumer: str = DEFAULT_CONSUMER
    lease_seconds: int = DEFAULT_LEASE_SECONDS
    deadline_seconds: int = DEFAULT_DEADLINE_SECONDS
    result_retention: int = RESULT_HARD_CAP_SECONDS
    poll_wait_ms: int = 100
    cleanup_max_entries: int = STREAM_CLEANUP_MAX_ENTRIES

    def __post_init__(self) -> None:
        validate_consumer(self.consumer)
        if (
            isinstance(self.lease_seconds, bool)
            or not isinstance(self.lease_seconds, int)
            or self.lease_seconds < 1
            or self.lease_seconds > 600
        ):
            raise ValueError("invalid lease")
        if (
            isinstance(self.deadline_seconds, bool)
            or not isinstance(self.deadline_seconds, int)
            or self.deadline_seconds < 1
            or self.lease_seconds > self.deadline_seconds
        ):
            raise ValueError("invalid deadline")
        if (
            isinstance(self.result_retention, bool)
            or not isinstance(self.result_retention, int)
            or self.result_retention < 1
        ):
            raise ValueError("invalid retention")
        result_ttl(self.result_retention)
        if (
            isinstance(self.poll_wait_ms, bool)
            or not isinstance(self.poll_wait_ms, int)
            or self.poll_wait_ms < 0
            or self.poll_wait_ms > 60_000
        ):
            raise ValueError("invalid poll wait")
        if (
            isinstance(self.cleanup_max_entries, bool)
            or not isinstance(self.cleanup_max_entries, int)
            or self.cleanup_max_entries < 1
            or self.cleanup_max_entries > STREAM_CLEANUP_MAX_ENTRIES
        ):
            raise ValueError("invalid cleanup bound")


@dataclass(frozen=True)
class WorkerCycleResult:
    processed: bool = False
    job_id: str | None = None
    terminal_state: str | None = None
    reclaimed: bool = False
    delivery_count: int = 0
    acked: bool = False
    skipped: str | None = None
    cleanup: StreamCleanupResult | None = None
    error_code: str | None = None


@dataclass(frozen=True)
class WorkerRunResult:
    cycles: int
    processed: int
    errors: int
    cleanup_deleted: int
    stopped: bool


class StubContext:
    """Safe-boundary context for the deterministic stub (no model/tool calls)."""

    def __init__(
        self,
        worker: JournalWorker,
        job: ClaimedJob,
        claim_token: str,
        deadline_at: float,
    ) -> None:
        self._worker = worker
        self._job = job
        self._claim_token = claim_token
        self.deadline_at = deadline_at
        self.cancelled = False
        self.timed_out = False
        self.aborted = False
        self.ack_safe = False
        self.storage_failed = False

    async def checkpoint(self, progress: int, phase: str) -> bool:
        """Record coarse progress and stop at a safe boundary if required."""
        if self.cancelled or self.timed_out or self.aborted or self.storage_failed:
            return False
        if self._worker.clock() >= self.deadline_at:
            self.timed_out = True
            return False
        try:
            outcome = await self._worker.store.record_progress(
                self._job.job_id,
                claim_token=self._claim_token,
                progress=progress,
                phase=phase,
                lease_seconds=self._worker.config.lease_seconds,
            )
        except WorkerUnavailable:
            self.storage_failed = True
            return False
        if outcome.kind == "ok":
            if outcome.cancel_requested:
                self.cancelled = True
                return False
            return True
        if outcome.kind in ("terminal", "gone"):
            self.aborted = True
            self.ack_safe = True
            return False
        if outcome.kind in ("stale", "lease_expired", "unavailable"):
            self.aborted = True
            return False
        self.aborted = True
        return False


class StubExecutor(Protocol):
    async def __call__(
        self, job: ClaimedJob, context: StubContext
    ) -> JobResult | dict[str, Any] | None: ...


async def deterministic_stub(
    job: ClaimedJob, context: StubContext
) -> JobResult | None:
    """Side-effect-free deterministic stub with no professional claims."""
    if not await context.checkpoint(25, "preparing"):
        return None
    if not await context.checkpoint(60, "executing"):
        return None
    if not await context.checkpoint(90, "finalizing"):
        return None
    return JobResult(
        job_id=job.job_id,
        tool=job.tool,  # type: ignore[arg-type]
        result={"stub": True},
        warnings=[],
    )


DeterministicStub = deterministic_stub


class JournalWorker:
    """Single deterministic worker; concurrency is one by construction."""

    def __init__(
        self,
        store: WorkerStore,
        *,
        config: WorkerConfig | None = None,
        stub: StubExecutor | None = None,
        clock: Clock | None = None,
    ) -> None:
        self.store = store
        self.config = config or WorkerConfig()
        self.stub: StubExecutor = stub or deterministic_stub
        self.clock: Clock = clock or time.time
        self._retention = result_ttl(self.config.result_retention)
        self._group_ready = False

    @classmethod
    def from_settings(
        cls,
        store: WorkerStore,
        settings: Settings,
        *,
        consumer: str = DEFAULT_CONSUMER,
        poll_wait_ms: int = 100,
        cleanup_max_entries: int = STREAM_CLEANUP_MAX_ENTRIES,
        stub: StubExecutor | None = None,
        clock: Clock | None = None,
    ) -> JournalWorker:
        """Build a worker using T-024A's validated lease/deadline/retention settings."""
        config = WorkerConfig(
            consumer=consumer,
            lease_seconds=settings.job_lease_seconds,
            deadline_seconds=settings.job_deadline_seconds,
            result_retention=settings.result_retention,
            poll_wait_ms=poll_wait_ms,
            cleanup_max_entries=cleanup_max_entries,
        )
        return cls(store, config=config, stub=stub, clock=clock)

    @property
    def concurrency(self) -> int:
        return WORKER_CONCURRENCY

    async def cancel_job(self, binding: str, job_id: str) -> CancelOutcome:
        return await self.store.request_cancel(
            binding, job_id, result_retention=self._retention
        )

    async def cleanup_once(self) -> StreamCleanupResult:
        return await self.store.cleanup_stream(
            max_entries=self.config.cleanup_max_entries
        )

    async def _ack(self, entry_id: str) -> bool:
        try:
            return await self.store.ack(entry_id)
        except WorkerUnavailable:
            return False

    async def _commit_and_ack(
        self,
        delivery: StreamDelivery,
        *,
        job_id: str,
        claim_token: str,
        state: str,
        error_code: str | None,
        result_json: str | None,
    ) -> WorkerCycleResult:
        try:
            outcome = await self.store.commit_terminal(
                job_id,
                claim_token=claim_token,
                state=state,
                error_code=error_code,
                result_json=result_json,
                result_retention=self._retention,
            )
        except WorkerUnavailable:
            return WorkerCycleResult(
                job_id=job_id,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                error_code="E_UNAVAILABLE",
            )
        if outcome.kind in ("ok", "already_terminal", "gone"):
            acked = await self._ack(delivery.entry_id)
            return WorkerCycleResult(
                processed=True,
                job_id=job_id,
                terminal_state=outcome.state,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                acked=acked,
                error_code=None if acked else "E_UNAVAILABLE",
            )
        if outcome.kind in ("stale", "lease_expired", "not_ready"):
            return WorkerCycleResult(
                job_id=job_id,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                skipped=outcome.kind,
            )
        return WorkerCycleResult(
            job_id=job_id,
            reclaimed=delivery.reclaimed,
            delivery_count=delivery.delivery_count,
            error_code="E_UNAVAILABLE",
        )

    async def process_delivery(self, delivery: StreamDelivery) -> WorkerCycleResult:
        if delivery.job_id is None:
            acked = await self._ack(delivery.entry_id)
            return WorkerCycleResult(
                processed=True,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                acked=acked,
                skipped="malformed",
                error_code=None if acked else "E_UNAVAILABLE",
            )
        job_id = delivery.job_id
        try:
            validate_job_id(job_id)
        except ValueError:
            acked = await self._ack(delivery.entry_id)
            return WorkerCycleResult(
                processed=True,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                acked=acked,
                skipped="malformed",
                error_code=None if acked else "E_UNAVAILABLE",
            )
        claim_token = secrets.token_hex(16)
        try:
            claim = await self.store.claim(
                job_id,
                claim_token=claim_token,
                lease_seconds=self.config.lease_seconds,
                delivery_count=delivery.delivery_count,
                reclaimed=delivery.reclaimed,
                result_retention=self._retention,
            )
        except WorkerUnavailable:
            return WorkerCycleResult(
                job_id=job_id,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                error_code="E_UNAVAILABLE",
            )
        if claim.kind in ("terminal", "gone", "failed_exhausted"):
            acked = await self._ack(delivery.entry_id)
            return WorkerCycleResult(
                processed=True,
                job_id=job_id,
                terminal_state=claim.terminal_state,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                acked=acked,
                error_code=None if acked else "E_UNAVAILABLE",
            )
        if claim.kind == "not_eligible":
            return WorkerCycleResult(
                job_id=job_id,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                skipped="not_eligible",
            )
        if claim.kind != "claimed" or claim.claimed is None:
            return WorkerCycleResult(
                job_id=job_id,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                error_code="E_UNAVAILABLE",
            )
        job = claim.claimed
        if job.cancel_requested:
            return await self._commit_and_ack(
                delivery,
                job_id=job.job_id,
                claim_token=claim_token,
                state="cancelled",
                error_code="E_CANCELLED",
                result_json=None,
            )

        deadline_at = self.clock() + float(self.config.deadline_seconds)
        context = StubContext(self, job, claim_token, deadline_at)
        stub_failed = False
        result_value: JobResult | dict[str, Any] | None = None
        try:
            remaining = max(0.001, deadline_at - self.clock())
            result_value = await asyncio.wait_for(
                self.stub(job, context), timeout=remaining
            )
        except TimeoutError:
            context.timed_out = True
        except asyncio.CancelledError:
            raise
        except Exception:
            stub_failed = True
        if self.clock() >= deadline_at:
            context.timed_out = True

        if context.storage_failed:
            return WorkerCycleResult(
                job_id=job.job_id,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                error_code="E_UNAVAILABLE",
            )
        if context.aborted:
            if context.ack_safe:
                acked = await self._ack(delivery.entry_id)
                return WorkerCycleResult(
                    processed=True,
                    job_id=job.job_id,
                    terminal_state=None,
                    reclaimed=delivery.reclaimed,
                    delivery_count=delivery.delivery_count,
                    acked=acked,
                    skipped="terminal",
                    error_code=None if acked else "E_UNAVAILABLE",
                )
            return WorkerCycleResult(
                job_id=job.job_id,
                reclaimed=delivery.reclaimed,
                delivery_count=delivery.delivery_count,
                skipped="stale",
            )
        if context.cancelled:
            return await self._commit_and_ack(
                delivery,
                job_id=job.job_id,
                claim_token=claim_token,
                state="cancelled",
                error_code="E_CANCELLED",
                result_json=None,
            )
        if context.timed_out:
            return await self._commit_and_ack(
                delivery,
                job_id=job.job_id,
                claim_token=claim_token,
                state="failed",
                error_code="E_TIMEOUT",
                result_json=None,
            )
        if stub_failed or result_value is None:
            return await self._commit_and_ack(
                delivery,
                job_id=job.job_id,
                claim_token=claim_token,
                state="failed",
                error_code="E_INTERNAL",
                result_json=None,
            )
        try:
            result = (
                result_value
                if isinstance(result_value, JobResult)
                else JobResult.model_validate(result_value)
            )
            if result.job_id != job.job_id or result.tool != job.tool:
                raise ValueError("invalid result")
            result_json = validate_result_json(
                job.job_id,
                job.tool,
                result.model_dump_json(by_alias=True),
            )
        except (ValidationError, ValueError, TypeError):
            return await self._commit_and_ack(
                delivery,
                job_id=job.job_id,
                claim_token=claim_token,
                state="failed",
                error_code="E_INTERNAL",
                result_json=None,
            )
        if not await context.checkpoint(95, "finalizing"):
            if context.storage_failed:
                return WorkerCycleResult(
                    job_id=job.job_id,
                    reclaimed=delivery.reclaimed,
                    delivery_count=delivery.delivery_count,
                    error_code="E_UNAVAILABLE",
                )
            if context.aborted:
                if context.ack_safe:
                    acked = await self._ack(delivery.entry_id)
                    return WorkerCycleResult(
                        processed=True,
                        job_id=job.job_id,
                        terminal_state=None,
                        reclaimed=delivery.reclaimed,
                        delivery_count=delivery.delivery_count,
                        acked=acked,
                        skipped="terminal",
                        error_code=None if acked else "E_UNAVAILABLE",
                    )
                return WorkerCycleResult(
                    job_id=job.job_id,
                    reclaimed=delivery.reclaimed,
                    delivery_count=delivery.delivery_count,
                    skipped="stale",
                )
            if context.cancelled:
                return await self._commit_and_ack(
                    delivery,
                    job_id=job.job_id,
                    claim_token=claim_token,
                    state="cancelled",
                    error_code="E_CANCELLED",
                    result_json=None,
                )
            if context.timed_out:
                return await self._commit_and_ack(
                    delivery,
                    job_id=job.job_id,
                    claim_token=claim_token,
                    state="failed",
                    error_code="E_TIMEOUT",
                    result_json=None,
                )
        return await self._commit_and_ack(
            delivery,
            job_id=job.job_id,
            claim_token=claim_token,
            state="succeeded",
            error_code=None,
            result_json=result_json,
        )

    async def _delivery_once(self) -> StreamDelivery | None:
        if not self._group_ready:
            try:
                await self.store.ensure_group()
            except WorkerUnavailable:
                raise
            self._group_ready = True
        try:
            reclaimed = await self.store.auto_claim(
                self.config.consumer,
                min_idle_ms=self.config.lease_seconds * 1000,
            )
        except WorkerUnavailable:
            raise
        if reclaimed is not None:
            return reclaimed
        return await self.store.read_new(
            self.config.consumer, block_ms=self.config.poll_wait_ms
        )

    async def process_once(self) -> WorkerCycleResult:
        """Claim at most one delivery, handle it, then run bounded cleanup."""
        delivery: StreamDelivery | None = None
        error_code: str | None = None
        try:
            delivery = await self._delivery_once()
        except WorkerUnavailable:
            error_code = "E_UNAVAILABLE"
        if delivery is None:
            result = WorkerCycleResult(error_code=error_code)
        else:
            result = await self.process_delivery(delivery)
            if error_code is not None and result.error_code is None:
                result = WorkerCycleResult(
                    processed=result.processed,
                    job_id=result.job_id,
                    terminal_state=result.terminal_state,
                    reclaimed=result.reclaimed,
                    delivery_count=result.delivery_count,
                    acked=result.acked,
                    skipped=result.skipped,
                    cleanup=result.cleanup,
                    error_code=error_code,
                )
        cleanup: StreamCleanupResult | None = None
        try:
            cleanup = await self.cleanup_once()
        except WorkerUnavailable:
            cleanup = None
            if result.error_code is None:
                result = WorkerCycleResult(
                    processed=result.processed,
                    job_id=result.job_id,
                    terminal_state=result.terminal_state,
                    reclaimed=result.reclaimed,
                    delivery_count=result.delivery_count,
                    acked=result.acked,
                    skipped=result.skipped,
                    cleanup=result.cleanup,
                    error_code="E_UNAVAILABLE",
                )
        return WorkerCycleResult(
            processed=result.processed,
            job_id=result.job_id,
            terminal_state=result.terminal_state,
            reclaimed=result.reclaimed,
            delivery_count=result.delivery_count,
            acked=result.acked,
            skipped=result.skipped,
            cleanup=cleanup,
            error_code=result.error_code,
        )

    async def run_forever(
        self,
        *,
        stop_event: asyncio.Event | None = None,
        max_cycles: int | None = None,
    ) -> WorkerRunResult:
        """Bounded poll loop; waits are bounded and shutdown stops new claims."""
        if max_cycles is not None and (
            isinstance(max_cycles, bool) or max_cycles < 0
        ):
            raise ValueError("invalid cycle bound")
        stop = stop_event or asyncio.Event()
        cycles = 0
        processed = 0
        errors = 0
        cleanup_deleted = 0
        wait_seconds = max(0.001, self.config.poll_wait_ms / 1000.0)
        while not stop.is_set() and (max_cycles is None or cycles < max_cycles):
            result = await self.process_once()
            cycles += 1
            if result.processed:
                processed += 1
            if result.error_code is not None:
                errors += 1
            if result.cleanup is not None:
                cleanup_deleted += result.cleanup.deleted
            if stop.is_set() or (max_cycles is not None and cycles >= max_cycles):
                break
            if not result.processed:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=wait_seconds)
        return WorkerRunResult(
            cycles=cycles,
            processed=processed,
            errors=errors,
            cleanup_deleted=cleanup_deleted,
            stopped=stop.is_set(),
        )
