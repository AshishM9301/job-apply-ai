"""T-024C isolated real-Redis Streams worker integration suite (Redis 7.2).

Run explicitly against an invocation-created isolated Redis with persistence
disabled:

    APPLYSMART_TEST_REDIS_URL=redis://redis:6379/0 \
      /app/.venv/bin/pytest -q -p no:cacheprovider tests/redis_worker_integration.py
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import time
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

import pytest
from redis.asyncio import Redis

from schemas.jobs import JobResult
from storage import keys
from storage.admission import (
    AdmissionRequest,
    RedisAdmission,
    active_key,
    index_key,
    job_key,
)
from storage.worker import (
    CONSUMER_GROUP,
    DEAD_STREAM_KEY,
    STREAM_KEY,
    JobRecord,
    RedisWorkerStore,
    StreamCleanupResult,
)
from workers.worker import (
    JournalWorker,
    StubContext,
    WorkerConfig,
)

REDIS_URL = os.environ.get("APPLYSMART_TEST_REDIS_URL")

pytestmark = pytest.mark.skipif(
    not REDIS_URL,
    reason="requires APPLYSMART_TEST_REDIS_URL on an isolated real Redis 7.2",
)

BINDING = "a" * 64
OTHER_BINDING = "e" * 64
DIGEST = "b" * 64
IP_BUCKET = "c" * 64
GLOBAL_BUCKET = "0" * 64
TOOL = "resume_analyzer"
INPUT_SENTINEL = "SYNTHETIC_REAL_WORKER_INPUT_DO_NOT_RETURN"
QUEUE_KEY = "queue:jobs"
JOB_TTL = 1800
SESSION_JOBS_TTL = 86400


def async_test[T](fn: Callable[..., Coroutine[Any, Any, T]]) -> Callable[..., T]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> T:
        return asyncio.run(fn(*args, **kwargs))

    return run


def _client() -> Redis:
    assert REDIS_URL is not None
    return Redis.from_url(REDIS_URL, decode_responses=True)


def _request(
    *,
    handle: str | None = None,
    binding: str = BINDING,
    digest: str = DIGEST,
    idempotency_key: str | None = None,
    job_id: str | None = None,
    active_cap: int = 100,
    queue_cap: int = 100,
) -> AdmissionRequest:
    return AdmissionRequest(
        handle=handle or f"hdl_{uuid.uuid4().hex}{uuid.uuid4().hex}",
        binding=binding,
        digest=digest,
        idempotency_key=idempotency_key or f"synthetic_{uuid.uuid4().hex[:16]}",
        tool=TOOL,
        job_id=job_id or f"job_{uuid.uuid4().hex}",
        active_cap=active_cap,
        queue_cap=queue_cap,
        window=30,
    )


async def _window(client: Redis) -> int:
    seconds = int((await client.time())[0])
    day_start = seconds // 86400 * 86400
    if day_start + 86400 - seconds < 15:
        await asyncio.sleep(day_start + 86400 - seconds + 1)
        seconds = int((await client.time())[0])
        day_start = seconds // 86400 * 86400
    return day_start


def _descriptor(request: AdmissionRequest, window_start: int) -> dict[str, Any]:
    return {
        "binding": request.binding,
        "digest": request.digest,
        "idempotencyKey": request.idempotency_key,
        "tool": request.tool,
        "rules": [
            {
                "key": f"rl:session-daily:{request.binding}:{window_start}",
                "limit": 100,
            },
            {
                "key": f"rl:ip-daily:{IP_BUCKET}:{window_start}",
                "limit": 100,
            },
            {
                "key": f"rl:global-daily:{GLOBAL_BUCKET}:{window_start}",
                "limit": 1000,
            },
        ],
        "windowStart": window_start,
        "windowEnd": window_start + 86400,
    }


async def _admit(
    client: Redis, request: AdmissionRequest, window_start: int
) -> None:
    descriptor = _descriptor(request, window_start)
    await client.set(
        f"admit:{request.handle}", json.dumps(descriptor), ex=60
    )
    idx = f"admit:idx:{request.binding}"
    await client.sadd(idx, f"admit:{request.handle}")
    await client.expire(idx, 60)
    admission = RedisAdmission(client)
    result = await admission.admit(request)
    assert result.accepted and result.job_id == request.job_id


async def _job(client: Redis, job_id: str) -> dict[str, Any]:
    raw = await client.get(job_key(job_id))
    assert raw is not None
    return json.loads(str(raw))


def _worker(
    store: RedisWorkerStore,
    *,
    lease_seconds: int = 1,
    deadline_seconds: int = 10,
    result_retention: int = 900,
    stub: Any = None,
) -> JournalWorker:
    return JournalWorker(
        store,
        config=WorkerConfig(
            lease_seconds=lease_seconds,
            deadline_seconds=deadline_seconds,
            result_retention=result_retention,
            poll_wait_ms=0,
        ),
        stub=stub,
        clock=time.time,
    )


class Recorder:
    """Records only arguments passed to the worker Redis boundary."""

    def __init__(self, inner: Redis) -> None:
        self.inner = inner
        self.calls: list[str] = []

    async def eval(self, script: str, numkeys: int, *keys_and_args: object) -> Any:
        self.calls.append(
            "\n".join([script, str(numkeys), *(str(item) for item in keys_and_args)])
        )
        return await self.inner.eval(script, numkeys, *keys_and_args)

    async def execute_command(self, *args: object) -> Any:
        self.calls.append("\n".join(str(item) for item in args))
        return await self.inner.execute_command(*args)


@async_test
async def test_real_worker_complete_ack_cleanup_ttls_and_result_schema() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        admission = RedisAdmission(client)
        store = RedisWorkerStore(client)
        request = _request(idempotency_key="synthetic_real_complete")
        await _admit(client, request, window_start)
        await client.set(keys.job_input_key(request.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        before = await client.time()
        started = time.perf_counter()
        result = await _worker(store).process_once()
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        after = await client.time()
        delta_us = (
            (int(after[0]) - int(before[0])) * 1_000_000
            + (int(after[1]) - int(before[1]))
        )
        queue_wait_ms = max(0.0, delta_us / 1000.0)
        assert result.processed is True
        assert result.job_id == request.job_id
        assert result.terminal_state == "succeeded"
        assert result.acked is True
        assert result.error_code is None
        assert result.cleanup is not None
        assert result.cleanup.deleted == 1
        assert result.cleanup.complete is True

        record = await _job(client, request.job_id)
        assert record["state"] == "succeeded"
        assert record["progress"] == 100
        assert record["phase"] == "completed"
        assert record["cancelRequested"] is False
        assert record["terminalAt"] == record["updatedAt"]
        assert record["expiresAt"] - record["terminalAt"] == 900
        assert "error" not in record
        result_raw = await client.get(keys.job_result_key(request.job_id))
        assert result_raw is not None
        parsed = JobResult.model_validate_json(str(result_raw))
        assert parsed.job_id == request.job_id
        assert parsed.tool == TOOL
        assert parsed.result == {"stub": True}
        assert parsed.usage.llm_calls == 0
        assert parsed.usage.input_tokens == 0
        assert parsed.usage.output_tokens == 0
        assert INPUT_SENTINEL not in str(result_raw)
        assert await client.exists(
            keys.job_input_key(request.job_id), active_key(BINDING), QUEUE_KEY
        ) == 0
        assert await client.smembers(keys.session_jobs_key(BINDING)) == {
            request.job_id
        }
        assert 0 < await client.ttl(job_key(request.job_id)) <= 900
        assert 0 < await client.ttl(keys.job_result_key(request.job_id)) <= 900
        assert await client.xlen(STREAM_KEY) == 0
        assert await client.xlen(DEAD_STREAM_KEY) == 0
        assert await client.xpending(STREAM_KEY, CONSUMER_GROUP) is None or (
            await client.xpending(STREAM_KEY, CONSUMER_GROUP)
        )["pending"] == 0
        state = await admission.state()
        assert state == {
            "counters": 3,
            "active": 0,
            "queue": 0,
            "jobs": 1,
            "stream": 0,
        }
        print(
            f"WORKER_REAL_SAMPLE process_ms={elapsed_ms:.3f} queue_clock_ms={queue_wait_ms:.3f}"
        )
    finally:
        await client.aclose()


@async_test
async def test_real_reclaim_stale_lease_and_delivery_attempt_bound() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        store = RedisWorkerStore(client)
        await store.ensure_group()
        first = _request(idempotency_key="synthetic_real_reclaim")
        await _admit(client, first, window_start)
        await client.set(keys.job_input_key(first.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        delivery = await store.read_new("dead-worker")
        assert delivery is not None and delivery.job_id == first.job_id
        token_one = "1" * 32
        claimed = await store.claim(
            first.job_id,
            claim_token=token_one,
            lease_seconds=1,
            delivery_count=delivery.delivery_count,
            reclaimed=False,
            result_retention=900,
        )
        assert claimed.kind == "claimed"
        await asyncio.sleep(2.1)
        recovered = await _worker(store, lease_seconds=1).process_once()
        assert recovered.processed is True
        assert recovered.job_id == first.job_id
        assert recovered.reclaimed is True
        assert recovered.delivery_count == 2
        assert recovered.terminal_state == "succeeded"
        assert recovered.acked is True
        assert (await _job(client, first.job_id))["state"] == "succeeded"
        stale = await store.commit_terminal(
            first.job_id,
            claim_token=token_one,
            state="failed",
            error_code="E_INTERNAL",
            result_json=None,
            result_retention=900,
        )
        assert stale.kind == "already_terminal"
        assert (await _job(client, first.job_id))["state"] == "succeeded"

        second = _request(idempotency_key="synthetic_real_attempts")
        await _admit(client, second, window_start)
        await client.set(keys.job_input_key(second.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        one = await store.read_new("dead-worker")
        assert one is not None and one.job_id == second.job_id
        assert (
            await store.claim(
                second.job_id,
                claim_token="2" * 32,
                lease_seconds=1,
                delivery_count=one.delivery_count,
                reclaimed=False,
                result_retention=900,
            )
        ).kind == "claimed"
        await asyncio.sleep(2.1)
        two = await store.auto_claim("dead-worker", min_idle_ms=1000)
        assert two is not None and two.delivery_count == 2
        await asyncio.sleep(2.1)
        three = await store.auto_claim("dead-worker", min_idle_ms=1000)
        assert three is not None and three.delivery_count == 3
        exhausted = await _worker(store).process_delivery(three)
        assert exhausted.processed is True
        assert exhausted.terminal_state == "failed"
        assert exhausted.acked is True
        record = await _job(client, second.job_id)
        assert record["state"] == "failed"
        assert record["error"] == {
            "code": "E_INTERNAL",
            "message": "Something went wrong.",
        }
        assert await client.exists(
            keys.job_input_key(second.job_id),
            active_key(BINDING),
            keys.job_result_key(second.job_id),
        ) == 0
        dead = await client.xrange(DEAD_STREAM_KEY)
        assert len(dead) == 1
        assert dead[0][1] == {"jobId": second.job_id}
        assert 0 < await client.ttl(DEAD_STREAM_KEY) <= 86400
        assert second.job_id in await client.smembers(keys.session_jobs_key(BINDING))
        cleanup = await store.cleanup_stream(max_entries=500)
        assert cleanup.deleted == 1 and cleanup.complete is True
        assert await client.xlen(STREAM_KEY) == 0
    finally:
        await client.aclose()


@async_test
async def test_real_queued_and_running_cancellation_and_foreign_binding() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        store = RedisWorkerStore(client)

        queued = _request(idempotency_key="synthetic_real_cancel_queued")
        await _admit(client, queued, window_start)
        await client.set(keys.job_input_key(queued.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        foreign = await store.request_cancel(
            OTHER_BINDING, queued.job_id, result_retention=900
        )
        assert foreign.kind == "not_found"
        assert (await _job(client, queued.job_id))["state"] == "queued"
        cancelled = await store.request_cancel(
            BINDING, queued.job_id, result_retention=900
        )
        assert cancelled.kind == "cancelled"
        record = await _job(client, queued.job_id)
        assert record["state"] == "cancelled"
        assert record["error"] == {"code": "E_CANCELLED", "message": "Cancelled."}
        assert record["cancelRequested"] is True
        assert await client.exists(
            keys.job_input_key(queued.job_id),
            active_key(BINDING),
            QUEUE_KEY,
            keys.job_result_key(queued.job_id),
        ) == 0
        assert queued.job_id in await client.smembers(keys.session_jobs_key(BINDING))
        drain = await _worker(store).process_once()
        assert drain.processed is True and drain.acked is True
        assert drain.terminal_state == "cancelled"
        assert await client.xlen(STREAM_KEY) == 0

        running = _request(idempotency_key="synthetic_real_cancel_running")
        await _admit(client, running, window_start)
        await client.set(keys.job_input_key(running.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        observed: list[bool] = []

        async def cancelling_stub(job: Any, context: StubContext) -> JobResult:
            assert await client.sismember(active_key(BINDING), job.job_id) == 1
            assert job.job_id not in await client.lrange(QUEUE_KEY, 0, -1)
            outcome = await store.request_cancel(
                BINDING, job.job_id, result_retention=900
            )
            assert outcome.kind == "cancel_requested"
            observed.append(await context.checkpoint(50, "executing"))
            return JobResult(job_id=job.job_id, tool=job.tool, result={"stub": True})  # type: ignore[arg-type]

        result = await _worker(store, stub=cancelling_stub).process_once()
        assert observed == [False]
        assert result.processed is True
        assert result.terminal_state == "cancelled"
        assert result.acked is True
        record = await _job(client, running.job_id)
        assert record["state"] == "cancelled"
        assert record["error"] == {"code": "E_CANCELLED", "message": "Cancelled."}
        assert await client.exists(
            keys.job_input_key(running.job_id),
            active_key(BINDING),
            keys.job_result_key(running.job_id),
        ) == 0
        assert await client.xlen(STREAM_KEY) == 0
    finally:
        await client.aclose()


@async_test
async def test_real_purge_races_and_terminal_ack_cleanup_interruption() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        admission = RedisAdmission(client)
        store = RedisWorkerStore(client)
        request = _request(idempotency_key="synthetic_real_purge_race")
        await _admit(client, request, window_start)
        await client.set(keys.job_input_key(request.job_id), INPUT_SENTINEL, ex=JOB_TTL)

        async def purge_during_stub(job: Any, context: StubContext) -> JobResult:
            purged = await admission.purge_binding(BINDING)
            assert purged.complete is True
            return JobResult(job_id=job.job_id, tool=job.tool, result={"stub": True})  # type: ignore[arg-type]

        result = await _worker(store, stub=purge_during_stub).process_once()
        assert result.processed is True
        assert result.acked is True
        assert result.terminal_state is None
        assert await client.exists(
            job_key(request.job_id),
            keys.job_input_key(request.job_id),
            keys.job_result_key(request.job_id),
            active_key(BINDING),
            keys.session_jobs_key(BINDING),
            index_key(BINDING),
            QUEUE_KEY,
        ) == 0
        assert await client.keys(f"idem:{BINDING}:*") == []
        assert await client.xlen(STREAM_KEY) == 0

        second = _request(idempotency_key="synthetic_real_commit_ack")
        await _admit(client, second, window_start)
        await client.set(keys.job_input_key(second.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        await store.ensure_group()
        delivery = await store.read_new("dead-worker")
        assert delivery is not None and delivery.job_id == second.job_id
        token = "3" * 32
        assert (
            await store.claim(
                second.job_id,
                claim_token=token,
                lease_seconds=1,
                delivery_count=delivery.delivery_count,
                reclaimed=False,
                result_retention=900,
            )
        ).kind == "claimed"
        result_json = JobResult(
            job_id=second.job_id, tool=TOOL, result={"stub": True}  # type: ignore[arg-type]
        ).model_dump_json(by_alias=True)
        assert (
            await store.commit_terminal(
                second.job_id,
                claim_token=token,
                state="succeeded",
                error_code=None,
                result_json=result_json,
                result_retention=900,
            )
        ).kind == "ok"
        purged = await admission.purge_binding(BINDING)
        assert purged.complete is True
        assert await store.ack(delivery.entry_id) is True
        cleanup = await store.cleanup_stream(max_entries=500)
        assert cleanup.complete is True
        assert await client.exists(
            job_key(second.job_id),
            keys.job_input_key(second.job_id),
            keys.job_result_key(second.job_id),
        ) == 0
        assert await client.xlen(STREAM_KEY) == 0

        # Terminal commit interrupted before XACK: reclaim acknowledges without re-execution.
        third = _request(idempotency_key="synthetic_real_terminal_ack_crash")
        await _admit(client, third, window_start)
        await client.set(keys.job_input_key(third.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        delivery_three = await store.read_new("dead-worker")
        assert delivery_three is not None and delivery_three.job_id == third.job_id
        assert (
            await store.claim(
                third.job_id,
                claim_token="4" * 32,
                lease_seconds=1,
                delivery_count=delivery_three.delivery_count,
                reclaimed=False,
                result_retention=900,
            )
        ).kind == "claimed"
        third_result = JobResult(
            job_id=third.job_id, tool=TOOL, result={"stub": True}  # type: ignore[arg-type]
        ).model_dump_json(by_alias=True)
        assert (
            await store.commit_terminal(
                third.job_id,
                claim_token="4" * 32,
                state="succeeded",
                error_code=None,
                result_json=third_result,
                result_retention=900,
            )
        ).kind == "ok"
        await asyncio.sleep(1.3)
        recovered = await _worker(store, lease_seconds=1).process_once()
        assert recovered.processed is True
        assert recovered.terminal_state == "succeeded"
        assert recovered.reclaimed is True
        assert recovered.delivery_count == 2
        assert recovered.acked is True
        assert await client.get(keys.job_result_key(third.job_id)) == third_result
        assert await client.xlen(STREAM_KEY) == 0
    finally:
        await client.aclose()


@async_test
async def test_real_repeated_cleanup_preserves_old_pending_and_bounds_stream() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        store = RedisWorkerStore(client)
        await store.ensure_group()
        old = _request(idempotency_key="synthetic_real_old_pending")
        await _admit(client, old, window_start)
        await client.set(keys.job_input_key(old.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        old_delivery = await store.read_new("old-consumer")
        assert old_delivery is not None and old_delivery.job_id == old.job_id
        loop_worker = _worker(store, lease_seconds=5)

        for index in range(10):
            request = _request(
                idempotency_key=f"synthetic_real_cycle_{index:02d}",
                job_id=f"job_{index + 20:020d}",
            )
            await _admit(client, request, window_start)
            await client.set(
                keys.job_input_key(request.job_id), INPUT_SENTINEL, ex=JOB_TTL
            )
            result = await loop_worker.process_once()
            assert result.terminal_state == "succeeded"
            assert await client.xlen(STREAM_KEY) <= 2
            assert (await _job(client, old.job_id))["state"] == "queued"
            pending = await client.xpending(STREAM_KEY, CONSUMER_GROUP)
            assert pending is not None and pending["pending"] == 1
        assert await client.xlen(STREAM_KEY) == 1
        assert await client.exists(keys.job_input_key(old.job_id)) == 1
        assert await client.xrange(STREAM_KEY) == [
            (old_delivery.entry_id, {"jobId": old.job_id})
        ]

        # The old pending job remains recoverable and completes with a bounded lease.
        await asyncio.sleep(1.5)
        recovered = await _worker(store, lease_seconds=1).process_once()
        assert recovered.processed is True
        assert recovered.job_id == old.job_id
        assert recovered.reclaimed is True
        assert recovered.terminal_state == "succeeded"
        assert recovered.acked is True
        assert (await _job(client, old.job_id))["state"] == "succeeded"
        assert await client.xlen(STREAM_KEY) == 0
        assert await client.exists(keys.job_input_key(old.job_id)) == 0

        # Interrupted bounded cleanup removes purged entries across retries.
        for index in range(5):
            request = _request(
                idempotency_key=f"synthetic_real_purge_cleanup_{index:02d}",
                job_id=f"job_{index + 50:020d}",
            )
            await _admit(client, request, window_start)
        await RedisAdmission(client).purge_binding(BINDING)
        assert await client.xlen(STREAM_KEY) == 5
        partial = await store.cleanup_stream(max_entries=2)
        assert partial.deleted == 2
        assert partial.examined == 2
        assert partial.complete is False
        rounds = 0
        final = partial
        while not final.complete and rounds < 10:
            final = await store.cleanup_stream(max_entries=2)
            rounds += 1
        assert final.complete is True
        assert await client.xlen(STREAM_KEY) == 0
    finally:
        await client.aclose()


@async_test
async def test_real_privacy_boundary_and_fail_closed_atomicity() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        store = RedisWorkerStore(client)
        request = _request(
            idempotency_key="synthetic_real_privacy",
            job_id="job_" + "d" * 24,
        )
        await _admit(client, request, window_start)
        await client.set(keys.job_input_key(request.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        recorder = Recorder(client)
        result = await _worker(RedisWorkerStore(recorder)).process_once()
        assert result.terminal_state == "succeeded"
        all_calls = "\n".join(recorder.calls)
        for forbidden in (
            INPUT_SENTINEL,
            IP_BUCKET,
            "rl:",
            "rules",
            "windowStart",
            BINDING,
        ):
            assert forbidden not in all_calls
        raw_result = await client.get(keys.job_result_key(request.job_id))
        assert raw_result is not None and INPUT_SENTINEL not in str(raw_result)
        assert INPUT_SENTINEL not in str(result)
        assert BINDING not in str(result)
        assert IP_BUCKET not in str(result)

        # Wrong-type queue: claim fails closed without mutating job or stream state.
        broken = _request(idempotency_key="synthetic_real_fail_closed")
        await _admit(client, broken, window_start)
        await client.set(keys.job_input_key(broken.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        await store.ensure_group()
        delivery = await store.read_new("dead-worker")
        assert delivery is not None and delivery.job_id == broken.job_id
        before_job = await _job(client, broken.job_id)
        before_pending = await client.xpending(STREAM_KEY, CONSUMER_GROUP)
        before_stream = await client.xrange(STREAM_KEY)
        await client.set(QUEUE_KEY, "wrong-type")
        failed = await _worker(store).process_delivery(delivery)
        assert failed.processed is False
        assert failed.error_code == "E_UNAVAILABLE"
        assert failed.acked is False
        assert await _job(client, broken.job_id) == before_job
        assert await client.xpending(STREAM_KEY, CONSUMER_GROUP) == before_pending
        assert await client.xrange(STREAM_KEY) == before_stream
        assert await client.get(QUEUE_KEY) == "wrong-type"
        # Repair queue type and verify the same pending job is still recoverable.
        await client.delete(QUEUE_KEY)
        await client.lpush(QUEUE_KEY, broken.job_id)
        await client.expire(QUEUE_KEY, JOB_TTL)
        recovered = await _worker(store).process_delivery(delivery)
        assert recovered.processed is True and recovered.terminal_state == "succeeded"
        assert recovered.acked is True
        assert (await _job(client, broken.job_id))["state"] == "succeeded"
        cleanup = await store.cleanup_stream(max_entries=500)
        assert cleanup.complete is True
        assert await client.xlen(STREAM_KEY) == 0

        # Wrong-type job key fails closed and is never overwritten.
        third = _request(idempotency_key="synthetic_real_wrong_job")
        await _admit(client, third, window_start)
        await client.delete(job_key(third.job_id))
        await client.lpush(job_key(third.job_id), "corrupted")
        wrong = await _worker(RedisWorkerStore(client)).process_once()
        assert wrong.processed is False
        assert wrong.error_code == "E_UNAVAILABLE"
        assert wrong.acked is False
        assert await client.lrange(job_key(third.job_id), 0, -1) == ["corrupted"]
    finally:
        await client.aclose()


async def _seed_record(
    client: Redis,
    job_id: str,
    *,
    now: int,
    state: str = "running",
    terminal: bool = False,
) -> None:
    terminal_at = now if terminal else None
    lease_until = now + 600 if state == "running" and not terminal else None
    claim_token = "a" * 32 if lease_until is not None else None
    record = JobRecord(
        job_id=job_id,
        session_binding=BINDING,
        tool=TOOL,
        state=state,
        progress=100 if terminal else 50,
        phase="completed" if state == "succeeded" else state,
        created_at=now,
        updated_at=now,
        expires_at=now + JOB_TTL,
        terminal_at=terminal_at,
        lease_until=lease_until,
        claim_token=claim_token,
        cancel_requested=False,
    )
    await client.set(keys.job_key(job_id), record.to_json(), ex=JOB_TTL)


@async_test
async def test_real_cleanup_continues_beyond_full_live_page_wraps_and_restart() -> None:
    client = _client()
    try:
        await client.flushdb()
        now = int((await client.time())[0])
        # Empty-page wrap branch: one live entry fills a one-entry budget.
        live_id = "job_" + "1" * 20
        await _seed_record(client, live_id, now=now, state="queued")
        await client.xadd(STREAM_KEY, {"jobId": live_id})
        store = RedisWorkerStore(client)
        first = await store.cleanup_stream(max_entries=1)
        assert first == StreamCleanupResult(deleted=0, examined=1, complete=False)
        wrapped = await store.cleanup_stream(max_entries=1)
        assert wrapped == StreamCleanupResult(deleted=0, examined=0, complete=True)
        assert await client.xlen(STREAM_KEY) == 1
        assert await client.get(keys.job_key(live_id)) is not None

        await client.flushdb()
        now = int((await client.time())[0])
        async with client.pipeline(transaction=False) as pipe:
            for index in range(1, 506):
                job_id = f"job_{index:020x}"
                record = JobRecord(
                    job_id=job_id,
                    session_binding=BINDING,
                    tool=TOOL,
                    state="queued",
                    progress=0,
                    phase="queued",
                    created_at=now,
                    updated_at=now,
                    expires_at=now + JOB_TTL,
                    cancel_requested=False,
                )
                pipe.set(keys.job_key(job_id), record.to_json(), ex=JOB_TTL)
                pipe.xadd(STREAM_KEY, {"jobId": job_id})
            for index in range(3):
                pipe.xadd(STREAM_KEY, {"jobId": f"job_{900 + index:020x}"})
            await pipe.execute()
        terminal_id = "job_" + "9" * 20
        await _seed_record(client, terminal_id, now=now, state="succeeded", terminal=True)
        await client.xadd(STREAM_KEY, {"jobId": terminal_id})
        assert await client.xlen(STREAM_KEY) == 509
        await client.xgroup_create(STREAM_KEY, CONSUMER_GROUP, "0")
        delivered = await client.xreadgroup(
            CONSUMER_GROUP, "old-consumer", {STREAM_KEY: ">"}, count=1
        )
        assert delivered and delivered[0][1][0][1]["jobId"].startswith("job_")
        pending_before = await client.xpending(STREAM_KEY, CONSUMER_GROUP)
        assert pending_before is not None and pending_before["pending"] == 1
        first_stream_ids = [entry[0] for entry in await client.xrange(STREAM_KEY)]

        store = RedisWorkerStore(client)
        part_one = await store.cleanup_stream(max_entries=500)
        assert part_one == StreamCleanupResult(deleted=0, examined=500, complete=False)
        assert await client.xlen(STREAM_KEY) == 509
        assert (await client.xpending(STREAM_KEY, CONSUMER_GROUP) or {}).get("pending") == 1
        part_two = await store.cleanup_stream(max_entries=500)
        assert part_two.deleted == 4
        assert part_two.complete is True
        assert await client.xlen(STREAM_KEY) == 505
        remaining_ids = [entry[0] for entry in await client.xrange(STREAM_KEY)]
        assert remaining_ids == first_stream_ids[:505]
        assert (await client.xpending(STREAM_KEY, CONSUMER_GROUP) or {}).get("pending") == 1
        assert await client.get(keys.job_key(f"job_{1:020x}")) is not None
        # The scan wrapped to the head; live entries are preserved and fill the next budget.
        wrapped_call = await store.cleanup_stream(max_entries=500)
        assert wrapped_call == StreamCleanupResult(
            deleted=0, examined=500, complete=False
        )
        assert await client.xlen(STREAM_KEY) == 505

        # Worker restart loses the in-memory cursor but repeated calls still progress beyond
        # a full page of live entries.
        async with client.pipeline(transaction=False) as pipe:
            for index in range(2):
                pipe.xadd(STREAM_KEY, {"jobId": f"job_{950 + index:020x}"})
            await pipe.execute()
        assert await client.xlen(STREAM_KEY) == 507
        restarted = RedisWorkerStore(client)
        restart_one = await restarted.cleanup_stream(max_entries=500)
        assert restart_one == StreamCleanupResult(
            deleted=0, examined=500, complete=False
        )
        restart_two = await restarted.cleanup_stream(max_entries=500)
        assert restart_two.deleted == 2
        assert restart_two.complete is True
        assert await client.xlen(STREAM_KEY) == 505
    finally:
        await client.aclose()


@async_test
async def test_real_reclaim_continues_across_empty_pending_pages() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        now = int((await client.time())[0])
        # Seed a full XAUTOCLAIM scan page of live pending entries before the eligible target.
        async with client.pipeline(transaction=False) as pipe:
            for index in range(12):
                job_id = f"job_{0x100 + index:020x}"
                record = JobRecord(
                    job_id=job_id,
                    session_binding=BINDING,
                    tool=TOOL,
                    state="running",
                    progress=50,
                    phase="running",
                    created_at=now,
                    updated_at=now,
                    expires_at=now + JOB_TTL,
                    lease_until=now + 600,
                    claim_token="b" * 32,
                    cancel_requested=False,
                )
                pipe.set(keys.job_key(job_id), record.to_json(), ex=JOB_TTL)
                pipe.xadd(STREAM_KEY, {"jobId": job_id})
            await pipe.execute()
        target = _request(idempotency_key="synthetic_real_reclaim_page")
        await _admit(client, target, window_start)
        await client.set(keys.job_input_key(target.job_id), INPUT_SENTINEL, ex=JOB_TTL)
        entries = await client.xrange(STREAM_KEY)
        assert len(entries) == 13
        await client.xgroup_create(STREAM_KEY, CONSUMER_GROUP, "0")
        delivered = await client.xreadgroup(
            CONSUMER_GROUP, "dead-worker", {STREAM_KEY: ">"}, count=13
        )
        assert delivered and len(delivered[0][1]) == 13
        await asyncio.sleep(2.1)
        # Reset idle time for the first 12 live pending entries so XAUTOCLAIM's first bounded
        # page returns no messages and a non-zero continuation cursor.
        for entry_id, _fields in entries[:12]:
            await client.execute_command(
                "XCLAIM", STREAM_KEY, CONSUMER_GROUP, "reset-consumer", "0", entry_id
            )
        store = RedisWorkerStore(client)
        worker = _worker(store, lease_seconds=2)
        first_cycle = await worker.process_once()
        assert first_cycle.processed is False
        assert first_cycle.error_code is None
        assert (await _job(client, target.job_id))["state"] == "queued"
        # Restart loses the in-memory cursor; repeated calls still reach the later eligible page.
        restarted_store = RedisWorkerStore(client)
        restarted_worker = _worker(restarted_store, lease_seconds=2)
        restart_cycle = await restarted_worker.process_once()
        assert restart_cycle.processed is False
        assert restart_cycle.error_code is None
        assert (await _job(client, target.job_id))["state"] == "queued"
        second_cycle = await restarted_worker.process_once()
        assert second_cycle.processed is True
        assert second_cycle.job_id == target.job_id
        assert second_cycle.reclaimed is True
        assert second_cycle.delivery_count == 2
        assert second_cycle.terminal_state == "succeeded"
        assert second_cycle.acked is True
        assert (await _job(client, target.job_id))["state"] == "succeeded"
        assert await client.xlen(STREAM_KEY) == 12
        pending = await client.xpending(STREAM_KEY, CONSUMER_GROUP)
        assert pending is not None and pending["pending"] == 12
        remaining = await client.xrange(STREAM_KEY)
        assert [entry[0] for entry in remaining] == [entry[0] for entry in entries[:12]]
        assert (await _job(client, entries[0][1]["jobId"]))["state"] == "running"
        # Fencing still rejects a late/duplicate claim against the reclaimed terminal job.
        late = await restarted_store.claim(
            target.job_id,
            claim_token="c" * 32,
            lease_seconds=2,
            delivery_count=3,
            reclaimed=True,
            result_retention=900,
        )
        assert late.kind == "terminal" and late.terminal_state == "succeeded"
        assert (await _job(client, target.job_id))["state"] == "succeeded"
    finally:
        await client.aclose()


@async_test
async def test_real_observed_processing_latency_samples() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        store = RedisWorkerStore(client)
        worker = _worker(store, lease_seconds=5)
        samples: list[float] = []
        for index in range(20):
            request = _request(
                idempotency_key=f"synthetic_real_timing_{index:02d}",
                job_id=f"job_{index + 80:020d}",
            )
            await _admit(client, request, window_start)
            started = time.perf_counter()
            result = await worker.process_once()
            samples.append((time.perf_counter() - started) * 1000.0)
            assert result.terminal_state == "succeeded"
            assert result.acked is True
        ordered = sorted(samples)
        median = (ordered[9] + ordered[10]) / 2
        print(
            "WORKER_TIMING n=20 "
            f"min_ms={ordered[0]:.3f} median_ms={median:.3f} "
            f"max_ms={ordered[-1]:.3f}"
        )
        assert await client.xlen(STREAM_KEY) == 0
    finally:
        await client.aclose()
