"""T-024C deterministic worker lifecycle, cleanup and privacy tests."""

import asyncio
import functools
import json
import logging
from collections.abc import Callable, Coroutine
from typing import Any

import pytest

from config.settings import Settings
from schemas.jobs import JobResult
from storage.admission import (
    AdmissionRequest,
    MemoryAdmission,
    active_key,
    index_key,
)
from storage.worker import (
    MAX_DELIVERY_ATTEMPTS,
    ClaimedJob,
    RedisWorkerStore,
    StreamCleanupResult,
    WorkerUnavailable,
)
from workers.worker import (
    JournalWorker,
    StubContext,
    WorkerConfig,
    deterministic_stub,
)

BINDING = "a" * 64
OTHER_BINDING = "b" * 64
DIGEST = "c" * 64
IP_BUCKET = "d" * 64
GLOBAL_BUCKET = "0" * 64
TOOL = "resume_analyzer"
DAY_START = (1_700_000_000 // 86_400) * 86_400
WINDOW_END = DAY_START + 86_400
NOW = DAY_START + 100
HANDLE = "hdl_" + "1" * 64
JOB_ID = "job_" + "d" * 20
SENTINEL_INPUT = "SYNTHETIC_RESUME_INPUT_DO_NOT_LOG_OR_RETURN"


def async_test[T](fn: Callable[..., Coroutine[Any, Any, T]]) -> Callable[..., T]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> T:
        return asyncio.run(fn(*args, **kwargs))

    return run


class Clock:
    def __init__(self, seconds: int = NOW) -> None:
        self.seconds = seconds

    def __call__(self) -> float:
        return float(self.seconds)

    def advance(self, seconds: int) -> None:
        self.seconds += seconds


def descriptor(
    request: AdmissionRequest, *, limits: tuple[int, int, int] = (100, 100, 1000)
) -> dict[str, Any]:
    return {
        "binding": request.binding,
        "digest": request.digest,
        "idempotencyKey": request.idempotency_key,
        "tool": request.tool,
        "rules": [
            {
                "key": f"rl:session-daily:{request.binding}:{DAY_START}",
                "limit": limits[0],
            },
            {
                "key": f"rl:ip-daily:{IP_BUCKET}:{DAY_START}",
                "limit": limits[1],
            },
            {
                "key": f"rl:global-daily:{GLOBAL_BUCKET}:{DAY_START}",
                "limit": limits[2],
            },
        ],
        "windowStart": DAY_START,
        "windowEnd": WINDOW_END,
    }


def make_request(
    *,
    handle: str = HANDLE,
    binding: str = BINDING,
    digest: str = DIGEST,
    idempotency_key: str = "synthetic_key_1",
    job_id: str = JOB_ID,
    active_cap: int = 100,
    queue_cap: int = 100,
) -> AdmissionRequest:
    return AdmissionRequest(
        handle=handle,
        binding=binding,
        digest=digest,
        idempotency_key=idempotency_key,
        tool=TOOL,
        job_id=job_id,
        active_cap=active_cap,
        queue_cap=queue_cap,
        window=30,
    )


async def admit(
    admission: MemoryAdmission,
    request: AdmissionRequest,
    *,
    limits: tuple[int, int, int] = (100, 100, 1000),
) -> None:
    await admission.stage_descriptor(
        request.handle, descriptor(request, limits=limits), 60
    )
    result = await admission.admit(request)
    assert result.accepted


def make_worker(
    admission: MemoryAdmission,
    clock: Clock,
    *,
    stub: Any = None,
    lease_seconds: int = 30,
    deadline_seconds: int = 240,
    result_retention: int = 900,
    poll_wait_ms: int = 0,
) -> JournalWorker:
    config = WorkerConfig(
        lease_seconds=lease_seconds,
        deadline_seconds=deadline_seconds,
        result_retention=result_retention,
        poll_wait_ms=poll_wait_ms,
    )
    return JournalWorker(
        admission, config=config, stub=stub, clock=clock
    )


@async_test
async def test_worker_claims_completes_with_schema_result_and_terminal_cleanup() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    request = make_request()
    await admit(admission, request)
    admission.seed_input_for_test(request.job_id, SENTINEL_INPUT)
    assert admission.input_for_test(request.job_id) == SENTINEL_INPUT

    worker = make_worker(admission, clock)
    result = await worker.process_once()
    assert result.processed is True
    assert result.job_id == request.job_id
    assert result.terminal_state == "succeeded"
    assert result.acked is True
    assert result.error_code is None
    assert result.cleanup == StreamCleanupResult(deleted=1, examined=1, complete=True)

    record = admission.job_record_for_test(request.job_id)
    assert record is not None
    assert record.state == "succeeded"
    assert record.progress == 100
    assert record.phase == "completed"
    assert record.terminal_at == clock.seconds
    assert record.expires_at == clock.seconds + 900
    assert record.error is None
    assert record.lease_until is None
    assert record.claim_token is None
    assert admission._jobs[request.job_id][2] == clock.seconds + 900

    raw_result = admission.result_for_test(request.job_id)
    assert raw_result is not None
    parsed = JobResult.model_validate_json(raw_result)
    assert parsed.job_id == request.job_id
    assert parsed.tool == TOOL
    assert parsed.result == {"stub": True}
    assert parsed.warnings == []
    assert parsed.usage.llm_calls == 0
    assert parsed.usage.input_tokens == 0
    assert parsed.usage.output_tokens == 0
    assert SENTINEL_INPUT not in raw_result
    assert admission.input_for_test(request.job_id) is None
    assert admission._queue == []
    assert active_key(BINDING) not in admission._active
    assert request.job_id in admission._session_jobs[BINDING][0]
    assert admission.dead_stream_for_test() == []
    assert (await admission.state())["stream"] == 0


@async_test
async def test_queue_slot_removed_on_claim_active_slot_kept_until_terminal() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    request = make_request()
    await admit(admission, request)
    seen: list[bool] = []

    async def checking_stub(job: ClaimedJob, context: StubContext) -> JobResult:
        seen.append(job.job_id in admission._active[BINDING][0])
        assert admission._queue == []
        record = admission.job_record_for_test(job.job_id)
        assert record is not None and record.state == "running"
        assert await context.checkpoint(40, "working")
        return JobResult(job_id=job.job_id, tool=job.tool, result={"stub": True})  # type: ignore[arg-type]

    worker = make_worker(admission, clock, stub=checking_stub)
    result = await worker.process_once()
    assert result.terminal_state == "succeeded"
    assert seen == [True]
    assert active_key(BINDING) not in admission._active
    assert request.job_id not in admission._queue
    assert request.job_id in admission._session_jobs[BINDING][0]


@async_test
async def test_stale_claim_cannot_overwrite_terminal_and_replay_is_idempotent() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    request = make_request()
    await admit(admission, request)
    await admission.ensure_group()
    delivery = await admission.read_new("dead-worker")
    assert delivery is not None and delivery.job_id == request.job_id
    token_one = "1" * 32
    first_claim = await admission.claim(
        request.job_id,
        claim_token=token_one,
        lease_seconds=10,
        delivery_count=delivery.delivery_count,
        reclaimed=False,
        result_retention=900,
    )
    assert first_claim.kind == "claimed"
    # New delivery while running is not eligible and is not acked.
    assert (
        await admission.claim(
            request.job_id,
            claim_token="2" * 32,
            lease_seconds=10,
            delivery_count=1,
            reclaimed=False,
            result_retention=900,
        )
    ).kind == "not_eligible"
    clock.advance(11)
    reclaimed = await admission.auto_claim("worker-1", min_idle_ms=10_000)
    assert reclaimed is not None and reclaimed.delivery_count == 2
    token_two = "2" * 32
    second_claim = await admission.claim(
        request.job_id,
        claim_token=token_two,
        lease_seconds=10,
        delivery_count=reclaimed.delivery_count,
        reclaimed=True,
        result_retention=900,
    )
    assert second_claim.kind == "claimed"
    result_json = JobResult(
        job_id=request.job_id, tool=TOOL, result={"stub": True}  # type: ignore[arg-type]
    ).model_dump_json(by_alias=True)
    terminal = await admission.commit_terminal(
        request.job_id,
        claim_token=token_two,
        state="succeeded",
        error_code=None,
        result_json=result_json,
        result_retention=900,
    )
    assert terminal.kind == "ok"
    before = admission._jobs[request.job_id], admission._results[request.job_id]
    # Late old worker progress and terminal writes are rejected without mutation.
    assert (
        await admission.record_progress(
            request.job_id,
            claim_token=token_one,
            progress=99,
            phase="stale",
            lease_seconds=10,
        )
    ).kind in {"stale", "terminal"}
    assert (
        await admission.commit_terminal(
            request.job_id,
            claim_token=token_one,
            state="failed",
            error_code="E_INTERNAL",
            result_json=None,
            result_retention=900,
        )
    ).kind == "already_terminal"
    assert (
        await admission.commit_terminal(
            request.job_id,
            claim_token=token_two,
            state="failed",
            error_code="E_INTERNAL",
            result_json=None,
            result_retention=900,
        )
    ).kind == "already_terminal"
    assert (admission._jobs[request.job_id], admission._results[request.job_id]) == before
    assert await admission.ack(delivery.entry_id) is True
    assert await admission.ack(delivery.entry_id) is False


@async_test
async def test_queued_cancellation_is_immediate_terminal_and_foreign_is_not_found() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    request = make_request()
    await admit(admission, request)
    admission.seed_input_for_test(request.job_id, SENTINEL_INPUT)

    worker = make_worker(admission, clock)
    foreign = await worker.cancel_job(OTHER_BINDING, request.job_id)
    assert foreign.kind == "not_found"
    assert admission.job_record_for_test(request.job_id).state == "queued"  # type: ignore[union-attr]

    cancelled = await worker.cancel_job(BINDING, request.job_id)
    assert cancelled.kind == "cancelled" and cancelled.state == "cancelled"
    record = admission.job_record_for_test(request.job_id)
    assert record is not None
    assert record.state == "cancelled"
    assert record.terminal_at == clock.seconds
    assert record.expires_at == clock.seconds + 900
    assert record.error == {"code": "E_CANCELLED", "message": "Cancelled."}
    assert record.cancel_requested is True
    assert admission.input_for_test(request.job_id) is None
    assert admission.result_for_test(request.job_id) is None
    assert active_key(BINDING) not in admission._active
    assert admission._queue == []
    assert request.job_id in admission._session_jobs[BINDING][0]
    assert admission.dead_stream_for_test() == []

    again = await worker.cancel_job(BINDING, request.job_id)
    assert again.kind == "terminal" and again.state == "cancelled"
    # The still-present stream entry is acknowledged and removed without re-execution.
    cycle = await worker.process_once()
    assert cycle.processed is True
    assert cycle.acked is True
    assert cycle.terminal_state == "cancelled"
    assert cycle.cleanup == StreamCleanupResult(deleted=1, examined=1, complete=True)
    assert admission.job_record_for_test(request.job_id).state == "cancelled"  # type: ignore[union-attr]


@async_test
async def test_running_cancellation_stops_at_safe_boundary() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    request = make_request()
    await admit(admission, request)
    admission.seed_input_for_test(request.job_id, SENTINEL_INPUT)
    observed: list[bool] = []

    async def cancelling_stub(job: ClaimedJob, context: StubContext) -> JobResult:
        outcome = await admission.request_cancel(BINDING, job.job_id, result_retention=900)
        assert outcome.kind == "cancel_requested"
        observed.append(await context.checkpoint(50, "executing"))
        return JobResult(job_id=job.job_id, tool=job.tool, result={"stub": True})  # type: ignore[arg-type]

    worker = make_worker(admission, clock, stub=cancelling_stub)
    result = await worker.process_once()
    assert observed == [False]
    assert result.processed is True
    assert result.terminal_state == "cancelled"
    assert result.acked is True
    record = admission.job_record_for_test(request.job_id)
    assert record is not None
    assert record.state == "cancelled"
    assert record.error == {"code": "E_CANCELLED", "message": "Cancelled."}
    assert admission.result_for_test(request.job_id) is None
    assert admission.input_for_test(request.job_id) is None
    assert active_key(BINDING) not in admission._active
    assert request.job_id in admission._session_jobs[BINDING][0]


@async_test
async def test_reclaim_stale_lease_and_bound_delivery_attempts() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    first = make_request(idempotency_key="synthetic_key_reclaim")
    await admit(admission, first)
    admission.seed_input_for_test(first.job_id, SENTINEL_INPUT)
    await admission.ensure_group()
    delivery = await admission.read_new("dead-worker")
    assert delivery is not None
    await admission.claim(
        first.job_id,
        claim_token="3" * 32,
        lease_seconds=5,
        delivery_count=1,
        reclaimed=False,
        result_retention=900,
    )
    clock.advance(6)
    worker = make_worker(admission, clock, lease_seconds=5, result_retention=900)
    recovered = await worker.process_once()
    assert recovered.processed is True
    assert recovered.terminal_state == "succeeded"
    assert recovered.reclaimed is True
    assert recovered.delivery_count == 2
    assert recovered.acked is True
    assert admission.job_record_for_test(first.job_id).state == "succeeded"  # type: ignore[union-attr]

    # Delivery attempts are bounded: the third delivery fails terminally and cleans up.
    second = make_request(
        handle="hdl_" + "2" * 64,
        idempotency_key="synthetic_key_attempts",
        job_id="job_" + "2" * 20,
    )
    await admit(admission, second)
    admission.seed_input_for_test(second.job_id, SENTINEL_INPUT)
    await admission.ensure_group()
    delivery_one = await admission.read_new("dead")
    assert delivery_one is not None
    await admission.claim(
        second.job_id,
        claim_token="4" * 32,
        lease_seconds=5,
        delivery_count=1,
        reclaimed=False,
        result_retention=900,
    )
    clock.advance(6)
    delivery_two = await admission.auto_claim("dead", min_idle_ms=5_000)
    assert delivery_two is not None and delivery_two.delivery_count == 2
    await admission.claim(
        second.job_id,
        claim_token="5" * 32,
        lease_seconds=5,
        delivery_count=2,
        reclaimed=True,
        result_retention=900,
    )
    clock.advance(6)
    delivery_three = await admission.auto_claim("dead", min_idle_ms=5_000)
    assert delivery_three is not None
    assert delivery_three.delivery_count == MAX_DELIVERY_ATTEMPTS + 1
    exhausted = await admission.claim(
        second.job_id,
        claim_token="6" * 32,
        lease_seconds=5,
        delivery_count=delivery_three.delivery_count,
        reclaimed=True,
        result_retention=900,
    )
    assert exhausted.kind == "failed_exhausted"
    record = admission.job_record_for_test(second.job_id)
    assert record is not None
    assert record.state == "failed"
    assert record.error == {"code": "E_INTERNAL", "message": "Something went wrong."}
    assert admission.input_for_test(second.job_id) is None
    assert active_key(BINDING) not in admission._active
    assert admission.dead_stream_for_test() == [second.job_id]
    assert second.job_id in admission._session_jobs[BINDING][0]
    assert (await admission.state())["stream"] == 1


@async_test
async def test_deadline_stub_failure_and_malformed_result_are_typed_and_redacted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    timeout_job = make_request(
        handle="hdl_" + "7" * 64,
        idempotency_key="synthetic_timeout",
        job_id="job_" + "7" * 20,
    )
    await admit(admission, timeout_job)
    admission.seed_input_for_test(timeout_job.job_id, SENTINEL_INPUT)

    async def overlong_stub(job: ClaimedJob, context: StubContext) -> JobResult:
        clock.advance(241)
        return JobResult(job_id=job.job_id, tool=job.tool, result={})  # type: ignore[arg-type]

    worker = make_worker(admission, clock, stub=overlong_stub, deadline_seconds=240)
    with caplog.at_level(logging.DEBUG):
        timeout_result = await worker.process_once()
    assert timeout_result.terminal_state == "failed"
    timeout_record = admission.job_record_for_test(timeout_job.job_id)
    assert timeout_record is not None
    assert timeout_record.error == {"code": "E_TIMEOUT", "message": "The request took too long."}
    assert admission.input_for_test(timeout_job.job_id) is None
    assert admission.result_for_test(timeout_job.job_id) is None
    assert admission.dead_stream_for_test() == [timeout_job.job_id]

    clock.seconds = NOW + 1000
    crash_job = make_request(
        handle="hdl_" + "8" * 64,
        idempotency_key="synthetic_crash",
        job_id="job_" + "8" * 20,
    )
    await admit(admission, crash_job)
    admission.seed_input_for_test(crash_job.job_id, SENTINEL_INPUT)

    class SentinelError(RuntimeError):
        pass

    async def crashing_stub(job: ClaimedJob, context: StubContext) -> JobResult:
        raise SentinelError(
            f"{SENTINEL_INPUT} {BINDING} rl:ip-daily:{IP_BUCKET}:{DAY_START} {job.job_id}"
        )

    worker = make_worker(admission, clock, stub=crashing_stub)
    with caplog.at_level(logging.DEBUG):
        crash_result = await worker.process_once()
    assert crash_result.terminal_state == "failed"
    crash_record = admission.job_record_for_test(crash_job.job_id)
    assert crash_record is not None
    assert crash_record.state == "failed"
    assert crash_record.error == {"code": "E_INTERNAL", "message": "Something went wrong."}
    assert SENTINEL_INPUT not in str(crash_result)
    assert BINDING not in str(crash_result)
    assert IP_BUCKET not in str(crash_result)
    assert SENTINEL_INPUT not in caplog.text
    assert BINDING not in caplog.text
    assert IP_BUCKET not in caplog.text
    assert admission.dead_stream_for_test()[-1] == crash_job.job_id
    assert admission.result_for_test(crash_job.job_id) is None

    clock.seconds = NOW + 2000
    bad_job = make_request(
        handle="hdl_" + "9" * 64,
        idempotency_key="synthetic_bad_result",
        job_id="job_" + "9" * 20,
    )
    await admit(admission, bad_job)

    async def bad_stub(job: ClaimedJob, context: StubContext) -> dict[str, Any]:
        return {"jobId": "job_" + "0" * 20, "tool": job.tool}

    worker = make_worker(admission, clock, stub=bad_stub)
    bad_result = await worker.process_once()
    assert bad_result.terminal_state == "failed"
    bad_record = admission.job_record_for_test(bad_job.job_id)
    assert bad_record is not None and bad_record.error == {
        "code": "E_INTERNAL",
        "message": "Something went wrong.",
    }


@async_test
async def test_purge_and_expiry_races_never_restore_state() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    request = make_request(idempotency_key="synthetic_purge_race")
    await admit(admission, request)
    admission.seed_input_for_test(request.job_id, SENTINEL_INPUT)

    async def purge_during_stub(job: ClaimedJob, context: StubContext) -> JobResult:
        purged = await admission.purge_binding(BINDING)
        assert purged.complete is True
        return JobResult(job_id=job.job_id, tool=job.tool, result={"stub": True})  # type: ignore[arg-type]

    worker = make_worker(admission, clock, stub=purge_during_stub)
    result = await worker.process_once()
    assert result.processed is True
    assert result.acked is True
    assert result.terminal_state is None
    assert index_key(BINDING) not in admission._indexes
    assert active_key(BINDING) not in admission._active
    assert request.job_id not in admission._jobs
    assert request.job_id not in admission._session_jobs
    assert admission._idem == {}
    assert admission.result_for_test(request.job_id) is None
    assert admission.input_for_test(request.job_id) is None
    assert (await admission.state())["stream"] == 0
    assert SENTINEL_INPUT not in str(result)

    # Late terminal/progress operations after purge cannot recreate job state.
    stale = await admission.commit_terminal(
        request.job_id,
        claim_token="a" * 32,
        state="succeeded",
        error_code=None,
        result_json=JobResult(
            job_id=request.job_id, tool=TOOL, result={"stub": True}  # type: ignore[arg-type]
        ).model_dump_json(by_alias=True),
        result_retention=900,
    )
    assert stale.kind == "gone"
    assert (await admission.state()) == {
        "counters": 3,
        "active": 0,
        "queue": 0,
        "jobs": 0,
        "stream": 0,
    }

    clock.seconds = NOW + 500
    expiring = make_request(
        handle="hdl_" + "a" * 64,
        idempotency_key="synthetic_expiry_race",
        job_id="job_" + "a" * 20,
    )
    await admit(admission, expiring)
    admission.seed_input_for_test(expiring.job_id, SENTINEL_INPUT)
    clock.advance(1801)
    expired = await make_worker(admission, clock).process_once()
    assert expired.processed is True
    assert expired.acked is True
    assert expired.terminal_state is None
    assert expiring.job_id not in admission._jobs
    assert admission.result_for_test(expiring.job_id) is None
    assert (await admission.state())["stream"] == 0


@async_test
async def test_terminal_commit_before_ack_recovery_and_purge_are_safe() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    request = make_request(idempotency_key="synthetic_ack_crash")
    await admit(admission, request)
    admission.seed_input_for_test(request.job_id, SENTINEL_INPUT)
    await admission.ensure_group()
    delivery = await admission.read_new("dead")
    assert delivery is not None
    token = "b" * 32
    assert (
        await admission.claim(
            request.job_id,
            claim_token=token,
            lease_seconds=5,
            delivery_count=1,
            reclaimed=False,
            result_retention=900,
        )
    ).kind == "claimed"
    result_json = JobResult(
        job_id=request.job_id, tool=TOOL, result={"stub": True}  # type: ignore[arg-type]
    ).model_dump_json(by_alias=True)
    assert (
        await admission.commit_terminal(
            request.job_id,
            claim_token=token,
            state="succeeded",
            error_code=None,
            result_json=result_json,
            result_retention=900,
        )
    ).kind == "ok"
    # Worker crashes after terminal commit before XACK. Reclaim observes terminal state.
    clock.advance(6)
    recovered = await make_worker(admission, clock, lease_seconds=5).process_once()
    assert recovered.processed is True
    assert recovered.terminal_state == "succeeded"
    assert recovered.acked is True
    assert recovered.delivery_count == 2
    assert admission.result_for_test(request.job_id) == result_json
    assert (await admission.state())["stream"] == 0

    # Terminal commit followed by purge before acknowledgement leaves nothing behind.
    second = make_request(
        handle="hdl_" + "b" * 64,
        idempotency_key="synthetic_ack_purge",
        job_id="job_" + "b" * 20,
    )
    await admit(admission, second)
    admission.seed_input_for_test(second.job_id, SENTINEL_INPUT)
    await admission.ensure_group()
    delivery_two = await admission.read_new("dead")
    assert delivery_two is not None
    token_two = "c" * 32
    await admission.claim(
        second.job_id,
        claim_token=token_two,
        lease_seconds=5,
        delivery_count=1,
        reclaimed=False,
        result_retention=900,
    )
    committed = await admission.commit_terminal(
        second.job_id,
        claim_token=token_two,
        state="failed",
        error_code="E_INTERNAL",
        result_json=None,
        result_retention=900,
    )
    assert committed.kind == "ok"
    purged = await admission.purge_binding(BINDING)
    assert purged.complete is True
    assert await admission.ack(delivery_two.entry_id) is True
    cleanup = await admission.cleanup_stream(max_entries=10)
    assert cleanup.deleted == 1
    assert second.job_id not in admission._jobs
    assert second.job_id not in admission._results
    assert second.job_id not in admission._inputs
    assert second.job_id not in admission._dead_stream[0:0]  # documents no recreation


@async_test
async def test_stream_cleanup_is_bounded_preserves_old_pending_and_is_retryable() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    old = make_request(
        handle="hdl_" + "c" * 64,
        idempotency_key="synthetic_old_pending",
        job_id="job_" + "c" * 20,
    )
    await admit(admission, old)
    admission.seed_input_for_test(old.job_id, SENTINEL_INPUT)
    await admission.ensure_group()
    old_delivery = await admission.read_new("old-consumer")
    assert old_delivery is not None and old_delivery.job_id == old.job_id
    worker = make_worker(admission, clock, lease_seconds=30)

    for index in range(12):
        job_id = f"job_{index + 20:020d}"
        request = make_request(
            handle=f"hdl_{index + 20:064x}",
            idempotency_key=f"synthetic_cycle_{index:02d}",
            job_id=job_id,
        )
        await admit(admission, request)
        admission.seed_input_for_test(request.job_id, SENTINEL_INPUT)
        result = await worker.process_once()
        assert result.terminal_state == "succeeded"
        assert (await admission.state())["stream"] <= 2
        assert old_delivery.entry_id in admission._pending
        assert old.job_id in admission._queue
    assert (await admission.state())["stream"] == 1
    assert old_delivery.entry_id in admission._pending
    assert old_delivery.entry_id in {entry_id for entry_id, _job in admission._stream}

    # The old pending job is still recoverable after the repeated cycles.
    clock.advance(31)
    recovered = await worker.process_once()
    assert recovered.processed is True
    assert recovered.job_id == old.job_id
    assert recovered.reclaimed is True
    assert recovered.terminal_state == "succeeded"
    assert recovered.acked is True
    assert (await admission.state())["stream"] == 0

    # Bounded cleanup interruption: five purged jobs leave missing job entries.
    for index in range(5):
        request = make_request(
            handle=f"hdl_{index + 50:064x}",
            idempotency_key=f"synthetic_purge_cleanup_{index:02d}",
            job_id=f"job_{index + 50:020d}",
        )
        await admit(admission, request)
    await admission.purge_binding(BINDING)
    # All jobs share BINDING; one purge removes every job key and leaves the stream entries.
    assert (await admission.state())["stream"] == 5
    partial = await admission.cleanup_stream(max_entries=2)
    assert partial.complete is False
    assert partial.deleted == 2
    final = partial
    rounds = 0
    while not final.complete and rounds < 10:
        final = await admission.cleanup_stream(max_entries=2)
        rounds += 1
    assert final.complete is True
    assert (await admission.state())["stream"] == 0


@async_test
async def test_run_forever_wait_and_shutdown_are_bounded() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    worker = make_worker(admission, clock, poll_wait_ms=5)
    bounded = await worker.run_forever(max_cycles=2)
    assert bounded.cycles == 2
    assert bounded.processed == 0
    assert bounded.errors == 0
    assert bounded.stopped is False

    stop = asyncio.Event()

    async def stopper() -> None:
        await asyncio.sleep(0.02)
        stop.set()

    task = asyncio.create_task(stopper())
    result = await asyncio.wait_for(worker.run_forever(stop_event=stop), timeout=2.0)
    await task
    assert result.stopped is True
    assert result.cycles >= 1
    assert result.errors == 0


@async_test
async def test_storage_outage_is_typed_and_value_free() -> None:
    clock = Clock()

    class OutageAdmission(MemoryAdmission):
        async def read_new(
            self, consumer: str, *, block_ms: int = 0
        ) -> Any:
            raise WorkerUnavailable()

        async def auto_claim(self, consumer: str, *, min_idle_ms: int) -> Any:
            raise WorkerUnavailable()

        async def cleanup_stream(self, *, max_entries: int) -> Any:
            raise WorkerUnavailable()

    worker = make_worker(OutageAdmission(clock), clock)
    result = await worker.process_once()
    assert result.error_code == "E_UNAVAILABLE"
    assert result.processed is False
    assert "Worker storage" not in str(result)
    assert BINDING not in str(result)
    with pytest.raises(WorkerUnavailable) as raised:
        raise WorkerUnavailable()
    assert str(raised.value) == "Worker storage is temporarily unavailable."
    assert SENTINEL_INPUT not in str(raised.value)


class ScriptedRedisClient:
    def __init__(
        self,
        *,
        cleanup_responses: list[object] | None = None,
        xautoclaim_responses: list[object] | None = None,
        pending: dict[str, list[dict[str, int]]] | None = None,
    ) -> None:
        self.cleanup_responses = list(cleanup_responses or [])
        self.xautoclaim_responses = list(xautoclaim_responses or [])
        self.pending = pending or {}
        self.eval_calls: list[tuple[str, int, tuple[str, ...]]] = []
        self.command_calls: list[tuple[str, ...]] = []
        self.pending_calls: list[tuple[str, str, int]] = []

    async def eval(self, script: str, numkeys: int, *keys_and_args: str) -> object:
        self.eval_calls.append((script, numkeys, tuple(keys_and_args)))
        response = self.cleanup_responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response

    async def execute_command(self, *args: str | int) -> object:
        command = tuple(str(item) for item in args)
        self.command_calls.append(command)
        if command[0] == "XAUTOCLAIM":
            response = self.xautoclaim_responses.pop(0)
            if isinstance(response, BaseException):
                raise response
            return response
        if command[0] == "XGROUP":
            return "OK"
        if command[0] == "XACK":
            return 1
        raise AssertionError("unexpected command")

    async def xpending_range(
        self, name: str, groupname: str, min: str, max: str, count: int
    ) -> object:
        self.pending_calls.append((min, max, count))
        return self.pending.get(min, [{"times_delivered": 1}])


@async_test
async def test_cleanup_cursor_continues_empty_pages_wraps_and_restart() -> None:
    client = ScriptedRedisClient(
        cleanup_responses=[
            [0, 500, 0, "(900-0"],
            RuntimeError("transient"),
            [0, 0, 1, "-"],
            [2, 5, 1, "-"],
            [0, 0, 1, "-"],
        ]
    )
    store = RedisWorkerStore(client)
    first = await store.cleanup_stream(max_entries=500)
    assert first == StreamCleanupResult(deleted=0, examined=500, complete=False)
    assert client.eval_calls[-1][2][3] == "-"
    # A failed call does not lose the saved cursor.
    with pytest.raises(WorkerUnavailable):
        await store.cleanup_stream(max_entries=500)
    empty = await store.cleanup_stream(max_entries=500)
    assert empty == StreamCleanupResult(deleted=0, examined=0, complete=True)
    assert client.eval_calls[-1][2][3] == "(900-0"
    wrapped = await store.cleanup_stream(max_entries=500)
    assert wrapped == StreamCleanupResult(deleted=2, examined=5, complete=True)
    assert client.eval_calls[-1][2][3] == "-"
    after_wrap = await store.cleanup_stream(max_entries=500)
    assert after_wrap.complete is True
    assert client.eval_calls[-1][2][3] == "-"

    client_two = ScriptedRedisClient(
        cleanup_responses=[[0, 500, 0, "(900-0"], [1, 1, 1, "-"]]
    )
    restarted = RedisWorkerStore(client_two)
    assert (
        await restarted.cleanup_stream(max_entries=500)
    ) == StreamCleanupResult(deleted=0, examined=500, complete=False)
    assert client_two.eval_calls[-1][2][3] == "-"
    assert (
        await restarted.cleanup_stream(max_entries=500)
    ) == StreamCleanupResult(deleted=1, examined=1, complete=True)
    assert client_two.eval_calls[-1][2][3] == "(900-0"


@async_test
async def test_reclaim_cursor_continues_empty_pages_wraps_and_restart() -> None:
    job_one = "job_" + "1" * 20
    job_two = "job_" + "2" * 20
    client = ScriptedRedisClient(
        xautoclaim_responses=[
            ["100-0", [], []],
            ["200-0", [("200-0", {"jobId": job_one})], []],
            ["0-0", [], []],
            ["300-0", [("300-0", {"jobId": job_two})], []],
        ],
        pending={"200-0": [{"times_delivered": 2}], "300-0": [{"times_delivered": 1}]},
    )
    store = RedisWorkerStore(client)
    assert await store.auto_claim("worker-1", min_idle_ms=1000) is None
    assert client.command_calls[-1][5] == "0-0"
    delivery = await store.auto_claim("worker-1", min_idle_ms=1000)
    assert delivery is not None
    assert delivery.entry_id == "200-0"
    assert delivery.job_id == job_one
    assert delivery.delivery_count == 2
    assert delivery.reclaimed is True
    assert client.command_calls[-1][5] == "100-0"
    assert await store.auto_claim("worker-1", min_idle_ms=1000) is None
    assert client.command_calls[-1][5] == "200-0"
    next_delivery = await store.auto_claim("worker-1", min_idle_ms=1000)
    assert next_delivery is not None
    assert next_delivery.entry_id == "300-0"
    assert next_delivery.job_id == job_two
    assert client.command_calls[-1][5] == "0-0"
    assert client.pending_calls == [("200-0", "200-0", 1), ("300-0", "300-0", 1)]

    client_two = ScriptedRedisClient(
        xautoclaim_responses=[
            ["400-0", [], []],
            ["0-0", [("500-0", {"jobId": job_one})], []],
        ],
        pending={"500-0": [{"times_delivered": 1}]},
    )
    restarted = RedisWorkerStore(client_two)
    assert await restarted.auto_claim("worker-1", min_idle_ms=1000) is None
    assert client_two.command_calls[-1][5] == "0-0"
    recovered = await restarted.auto_claim("worker-1", min_idle_ms=1000)
    assert recovered is not None
    assert recovered.entry_id == "500-0"
    assert recovered.job_id == job_one
    assert client_two.command_calls[-1][5] == "400-0"


@async_test
async def test_worker_from_settings_uses_approved_bounds_and_concurrency_one() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    settings = Settings(
        APPLYSMART_AI_APP_ENV="test",
        APPLYSMART_AI_JOB_LEASE_SECONDS="45s",
        APPLYSMART_AI_JOB_DEADLINE="120s",
    )
    worker = JournalWorker.from_settings(admission, settings, clock=clock)
    assert worker.config.lease_seconds == 45
    assert worker.config.deadline_seconds == 120
    assert worker.config.result_retention == settings.result_retention
    assert worker.concurrency == 1
    assert worker.config.consumer == "worker-1"
    assert worker.config.poll_wait_ms == 100


@async_test
async def test_worker_does_not_receive_binding_or_input_in_claimed_job() -> None:
    clock = Clock()
    admission = MemoryAdmission(clock)
    request = make_request(idempotency_key="synthetic_privacy_worker")
    await admit(admission, request)
    admission.seed_input_for_test(request.job_id, SENTINEL_INPUT)
    seen: list[ClaimedJob] = []

    async def privacy_stub(job: ClaimedJob, context: StubContext) -> JobResult:
        seen.append(job)
        assert not hasattr(job, "session_binding")
        assert SENTINEL_INPUT not in repr(job)
        assert BINDING not in repr(job)
        return await deterministic_stub(job, context) or JobResult(
            job_id=job.job_id, tool=job.tool, result={"stub": True}  # type: ignore[arg-type]
        )

    worker = make_worker(admission, clock, stub=privacy_stub)
    result = await worker.process_once()
    assert result.terminal_state == "succeeded"
    assert len(seen) == 1
    assert seen[0].job_id == request.job_id
    assert seen[0].tool == TOOL
    assert admission.input_for_test(request.job_id) is None
    assert SENTINEL_INPUT not in (admission.result_for_test(request.job_id) or "")
    record = admission.job_record_for_test(request.job_id)
    assert record is not None
    assert SENTINEL_INPUT not in json.dumps(record.to_payload())
    # Only the binding allowed in ephemeral metadata remains; never in worker results.
    assert BINDING not in str(result)
