"""Ephemeral storage, TTL, cleanup, purge, and sweeper tests (T-011)."""

import asyncio
import json
import logging
import re
from collections.abc import Callable, Coroutine
from typing import Any

import pytest

from storage.cleanup import cleanupExpiredOrphan, cleanupTerminalJob
from storage.errors import InvalidKeyError, InvalidTTLError, StorageUnavailableError
from storage.keys import (
    DEAD_STREAM_KEY,
    idempotency_key,
    job_id_from_key,
    job_input_key,
    job_key,
    job_result_key,
    session_jobs_key,
)
from storage.metrics import NoopCleanupMetrics
from storage.purge import purgeSessionBinding
from storage.store import MemoryStore, RedisStore
from storage.sweeper import SweepBudget, sweep
from storage.ttl import (
    DEAD_STREAM_TTL_SECONDS,
    IDEMPOTENCY_TTL_SECONDS,
    INPUT_HARD_CAP_SECONDS,
    INPUT_SWEEP_GRACE_SECONDS,
    RESULT_HARD_CAP_SECONDS,
    idempotency_ttl,
    input_ttl,
    require_positive_ttl,
    result_ttl,
)

NOW = 1_700_000_000
JOB_A = "job_" + "A" * 20
JOB_B = "job_" + "B" * 20
BINDING_A = "a" * 64
BINDING_B = "b" * 64
HASH_A = "0" * 64
HASH_B = "1" * 64
SENTINEL = "SENTINEL-PAYLOAD-DO-NOT-LOG"
REDIS_SENTINEL = "redis://SENTINEL-DO-NOT-LOG:6379/0"


def run(coroutine: Coroutine[Any, Any, Any]) -> Any:
    return asyncio.run(coroutine)


class Clock:
    def __init__(self, seconds: int = NOW) -> None:
        self.seconds = seconds

    def __call__(self) -> float:
        return self.seconds

    def advance(self, seconds: int) -> None:
        self.seconds += seconds


def make_store() -> tuple[MemoryStore, Clock]:
    clock = Clock()
    return MemoryStore(now=clock), clock


def message_of(fn: Callable[[], object]) -> str:
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - test helper inspects the message
        return str(exc)
    raise AssertionError("expected an error")


class TestKeyBuilders:
    @pytest.mark.parametrize(
        ("builder", "args", "expected"),
        [
            (job_key, (JOB_A,), f"job:{JOB_A}"),
            (job_input_key, (JOB_A,), f"job:input:{JOB_A}"),
            (job_result_key, (JOB_A,), f"job:result:{JOB_A}"),
            (session_jobs_key, (BINDING_A,), f"session_jobs:{BINDING_A}"),
            (idempotency_key, (BINDING_A, HASH_A), f"idem:{BINDING_A}:{HASH_A}"),
        ],
    )
    def test_valid_inputs_produce_exact_keys(
        self, builder: Callable[..., str], args: tuple[str, ...], expected: str
    ) -> None:
        assert builder(*args) == expected
        assert DEAD_STREAM_KEY == "stream:jobs:dead"

    @pytest.mark.parametrize(
        "bad",
        [
            "",
            "job_short",
            f"job_{'a' * 15}",
            f"job_{'a' * 55}",
            "job_a:b",
            "job_a..b",
            "job_a b",
            "job_a\nb",
        ],
    )
    def test_bad_job_ids_are_rejected_without_echoing(self, bad: str) -> None:
        for builder in (job_key, job_input_key, job_result_key):
            with pytest.raises(InvalidKeyError):
                builder(bad)
        if bad:
            assert bad not in message_of(lambda: job_key(bad))

    @pytest.mark.parametrize("bad", ["", "A" * 64, "g" * 64, "a" * 63, "a" * 65])
    def test_bad_bindings_and_hashes_are_rejected(self, bad: str) -> None:
        with pytest.raises(InvalidKeyError):
            session_jobs_key(bad)
        with pytest.raises(InvalidKeyError):
            idempotency_key(bad, HASH_A)
        with pytest.raises(InvalidKeyError):
            idempotency_key(BINDING_A, bad)

    def test_job_id_from_key_rejects_foreign_namespaces(self) -> None:
        assert job_id_from_key(job_key(JOB_A)) == JOB_A
        with pytest.raises(InvalidKeyError):
            job_id_from_key(job_input_key(JOB_A))
        with pytest.raises(InvalidKeyError):
            job_id_from_key(f"session_jobs:{BINDING_A}")


class TestTTLPolicy:
    @pytest.mark.parametrize("ttl", [0, -1, 24 * 3600 + 1, 1.5, True])
    def test_invalid_ttls_are_rejected(self, ttl: object) -> None:
        with pytest.raises(InvalidTTLError):
            require_positive_ttl(ttl)  # type: ignore[arg-type]

    def test_hard_caps(self) -> None:
        assert result_ttl(900) == 900
        assert result_ttl(7200) == RESULT_HARD_CAP_SECONDS == 1800
        assert INPUT_HARD_CAP_SECONDS == 1800
        assert idempotency_ttl() == IDEMPOTENCY_TTL_SECONDS == 600
        assert DEAD_STREAM_TTL_SECONDS == 86400

    def test_input_ttl_is_bounded_from_creation(self) -> None:
        assert input_ttl(NOW, NOW) == 1800
        assert input_ttl(NOW - 100, NOW) == 1700
        assert input_ttl(NOW - 1799, NOW) == 1

    def test_every_write_requires_a_positive_ttl(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            with pytest.raises(InvalidTTLError):
                await store.set("job:x", "value", 0)
            with pytest.raises(InvalidTTLError):
                await store.sadd("session_jobs:x", "member", -1)
            with pytest.raises(InvalidTTLError):
                await store.expire("job:x", 0)
            assert await store.exists("job:x") is False

        run(scenario())

    def test_redis_ttl_validation_precedes_driver_errors(self) -> None:
        unreachable = RedisStore("redis://127.0.0.1:1/0")

        async def invalid_set() -> None:
            await unreachable.set("job:x", "value", 0)

        async def negative_set() -> None:
            await unreachable.set("job:x", "value", -1)

        async def invalid_expire() -> None:
            await unreachable.expire("job:x", 0)

        async def valid_set() -> None:
            await unreachable.set("job:x", "value", 60)

        for scenario in (invalid_set, negative_set, invalid_expire):
            with pytest.raises(InvalidTTLError):
                run(scenario())
        with pytest.raises(StorageUnavailableError):
            run(valid_set())


class TestTerminalCleanup:
    @pytest.mark.parametrize("state", ["succeeded", "failed", "cancelled", "expired"])
    def test_terminal_cleanup_order_ttl_and_idempotency(self, state: str) -> None:
        store, clock = make_store()

        async def scenario() -> None:
            await store.set(job_input_key(JOB_A), SENTINEL, 1800)
            await store.set(job_key(JOB_A), json.dumps({"status": state}), 1800)
            await store.set(job_result_key(JOB_A), "result", 1800)
            await store.sadd(session_jobs_key(BINDING_A), JOB_A, 86400)

            first = await cleanupTerminalJob(
                store, JOB_A, clock(), result_retention=900, binding=BINDING_A
            )
            assert first.input_deleted is True
            assert first.metadata_ttl_updated is True
            assert first.result_ttl_updated is True
            assert first.index_member_removed is True
            assert await store.exists(job_input_key(JOB_A)) is False
            assert await store.ttl(job_key(JOB_A)) == 900
            assert await store.ttl(job_result_key(JOB_A)) == 900
            assert await store.smembers(session_jobs_key(BINDING_A)) == set()

            second = await cleanupTerminalJob(
                store, JOB_A, clock(), result_retention=900, binding=BINDING_A
            )
            assert second.input_deleted is False
            assert second.index_member_removed is False
            assert SENTINEL not in str(first) + str(second)

        run(scenario())

    def test_result_ttl_is_clamped_by_cleanup(self) -> None:
        store, clock = make_store()

        async def scenario() -> None:
            await store.set(job_key(JOB_A), "meta", 1800)
            await cleanupTerminalJob(store, JOB_A, clock(), result_retention=99999)
            assert await store.ttl(job_key(JOB_A)) == 1800

        run(scenario())

    def test_another_job_is_never_touched(self) -> None:
        store, clock = make_store()

        async def scenario() -> None:
            await store.set(job_input_key(JOB_A), "input-a", 1800)
            await store.set(job_input_key(JOB_B), "input-b", 1800)
            await cleanupTerminalJob(store, JOB_A, clock(), result_retention=900)
            assert await store.get(job_input_key(JOB_B)) == "input-b"

        run(scenario())


class TestOrphanCleanup:
    def test_queued_job_loses_input(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            await store.set(job_input_key(JOB_A), SENTINEL, 1800)
            result = await cleanupExpiredOrphan(store, JOB_A)
            assert result.input_deleted is True
            assert await store.exists(job_input_key(JOB_A)) is False
            assert SENTINEL not in str(result)

        run(scenario())

    def test_past_expiry_is_cleaned_and_second_run_is_noop(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            await store.set(job_input_key(JOB_A), "input", 1800)
            await store.set(job_key(JOB_A), json.dumps({"terminalAt": NOW - 10}), 1800)
            first = await cleanupExpiredOrphan(store, JOB_A)
            second = await cleanupExpiredOrphan(store, JOB_A)
            assert first.input_deleted is True
            assert second.input_deleted is False
            assert await store.ttl(job_key(JOB_A)) == 1

        run(scenario())


class TestSessionPurge:
    def test_purge_is_scoped_idempotent_and_safe(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            await store.sadd(session_jobs_key(BINDING_A), JOB_A, 86400)
            await store.sadd(session_jobs_key(BINDING_A), JOB_B, 86400)
            await store.sadd(session_jobs_key(BINDING_B), JOB_A, 86400)
            for job_id in (JOB_A, JOB_B):
                for builder in (job_key, job_input_key, job_result_key):
                    await store.set(builder(job_id), "x", 1800)
            await store.set(idempotency_key(BINDING_A, HASH_A), "x", 600)
            await store.set(idempotency_key(BINDING_B, HASH_B), "x", 600)

            result = await purgeSessionBinding(store, BINDING_A)
            assert result.complete is True
            assert result.deleted == 8  # 6 job keys + 1 idem + 1 index
            assert await store.exists(job_key(JOB_B)) is False
            assert await store.exists(idempotency_key(BINDING_B, HASH_B)) is True
            assert await store.exists(job_key(JOB_A)) is False

            second = await purgeSessionBinding(store, BINDING_A)
            assert second.deleted == 0
            assert second.complete is True
            assert BINDING_A not in str(result) + str(second)

        run(scenario())

    def test_budget_exhaustion_reports_incomplete(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            for index in range(5):
                await store.set(idempotency_key(BINDING_A, f"{index:064x}"), "x", 600)
            result = await purgeSessionBinding(store, BINDING_A, max_keys=2, max_iterations=2)
            assert result.complete is False
            assert result.deleted <= 3

        run(scenario())

    def test_non_hex_binding_is_rejected(self) -> None:
        store, _ = make_store()
        with pytest.raises(InvalidKeyError):
            run(purgeSessionBinding(store, "raw-session-id"))

    def test_iteration_exhaustion_does_not_claim_completion(self) -> None:
        store, _ = make_store()
        idem_key = idempotency_key(BINDING_A, HASH_A)

        async def scenario() -> None:
            for index in range(200):
                await store.set(f"filler:{index:04d}", "x", 1800)
            await store.set(idem_key, SENTINEL, 600)
            result = await purgeSessionBinding(
                store, BINDING_A, max_keys=500, max_iterations=1
            )
            assert result.complete is False
            assert await store.exists(idem_key) is True
            assert SENTINEL not in str(result)

        run(scenario())

    def test_fully_drained_purge_is_complete(self) -> None:
        store, _ = make_store()
        idem_key = idempotency_key(BINDING_A, HASH_A)

        async def scenario() -> None:
            await store.set(idem_key, "x", 600)
            result = await purgeSessionBinding(store, BINDING_A)
            assert result.complete is True
            assert await store.exists(idem_key) is False

        run(scenario())

    def test_key_budget_truncation_is_not_complete(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            for index in range(5):
                await store.set(idempotency_key(BINDING_A, f"{index:064x}"), "x", 600)
            result = await purgeSessionBinding(store, BINDING_A, max_keys=2, max_iterations=50)
            assert result.complete is False
            assert result.deleted == 2

        run(scenario())

    def test_zero_matches_are_complete(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            result = await purgeSessionBinding(store, BINDING_A)
            assert result.complete is True
            assert result.deleted == 0

        run(scenario())


class TestSweeper:
    def test_sweeper_deletes_orphans_and_empty_indexes_only(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            # No metadata and only 30 s left: inside the grace window.
            await store.set(job_input_key(JOB_A), SENTINEL, 30)
            await store.set(job_key(JOB_B), json.dumps({"terminalAt": NOW}), 1800)
            await store.set(job_input_key(JOB_B), "live", 1800)
            await store.sadd(session_jobs_key(BINDING_A), JOB_A, 86400)
            await store.sadd(session_jobs_key(BINDING_B), "stale", 86400)
            await store.srem(session_jobs_key(BINDING_B), "stale")

            result = await sweep(store)
            assert result.inputs_deleted == 1
            assert result.empty_indexes_deleted == 1
            assert result.complete is True
            assert await store.exists(job_input_key(JOB_A)) is False
            assert await store.get(job_input_key(JOB_B)) == "live"
            assert await store.exists(session_jobs_key(BINDING_B)) is False

            second = await sweep(store)
            assert second.inputs_deleted == 0
            assert second.empty_indexes_deleted == 0
            assert SENTINEL not in str(result) + str(second)

        run(scenario())

    def test_grace_preserves_fresh_input_without_metadata(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            await store.set(job_input_key(JOB_A), SENTINEL, INPUT_HARD_CAP_SECONDS)
            result = await sweep(store)
            assert result.inputs_deleted == 0
            assert await store.exists(job_input_key(JOB_A)) is True

        run(scenario())

    def test_grace_deletes_input_at_or_below_grace(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            await store.set(job_input_key(JOB_A), SENTINEL, INPUT_SWEEP_GRACE_SECONDS)
            result = await sweep(store)
            assert result.inputs_deleted == 1
            assert await store.exists(job_input_key(JOB_A)) is False

        run(scenario())

    def test_terminal_past_retention_is_deleted_regardless_of_ttl(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            await store.set(
                job_key(JOB_A),
                json.dumps({"terminalAt": NOW - 2 * RESULT_HARD_CAP_SECONDS}),
                1800,
            )
            await store.set(job_input_key(JOB_A), SENTINEL, INPUT_HARD_CAP_SECONDS)
            result = await sweep(store)
            assert result.inputs_deleted == 1
            assert await store.exists(job_input_key(JOB_A)) is False

        run(scenario())

    def test_unreadable_ttl_fails_safe(self) -> None:
        class TtlBrokenStore(MemoryStore):
            async def ttl(self, key: str) -> int | None:
                raise RuntimeError(REDIS_SENTINEL)

        store = TtlBrokenStore()

        async def scenario() -> None:
            await store.set(job_input_key(JOB_A), SENTINEL, INPUT_SWEEP_GRACE_SECONDS)
            result = await sweep(store)
            assert result.inputs_deleted == 0
            assert await store.exists(job_input_key(JOB_A)) is True

        run(scenario())

    def test_scan_budget_is_bounded(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            for index in range(100):
                await store.set(job_input_key(f"job_{index:020d}"), "input", 1800)
            before = store.scan_calls
            result = await sweep(store, budget=SweepBudget(max_keys=5, max_iterations=1))
            assert store.scan_calls - before <= 2
            assert result.keys_scanned <= 10
            assert result.complete is False

        run(scenario())

    def test_sweeper_completeness_follows_scan_flag(self) -> None:
        store, _ = make_store()

        async def scenario() -> None:
            for index in range(100):
                await store.set(job_input_key(f"job_{index:020d}"), "x", 1800)
            exhausted = await sweep(store, budget=SweepBudget(max_keys=5, max_iterations=1))
            assert exhausted.complete is False

            empty = MemoryStore()
            drained = await sweep(empty)
            assert drained.complete is True

        run(scenario())

    def test_store_failure_is_typed_and_sanitized(self, caplog: pytest.LogCaptureFixture) -> None:
        class BrokenStore(MemoryStore):
            async def scan(
                self, pattern: str, *, count: int, max_iterations: int, max_keys: int
            ) -> list[str]:
                raise RuntimeError(REDIS_SENTINEL)

        with caplog.at_level(logging.WARNING), pytest.raises(StorageUnavailableError) as raised:
            run(sweep(BrokenStore()))
        assert REDIS_SENTINEL not in str(raised.value)
        assert REDIS_SENTINEL not in caplog.text


class TestHooksAndSanitization:
    def test_noop_metrics_accept_value_free_calls(self) -> None:
        metrics = NoopCleanupMetrics()
        assert metrics.cleanupRun(12, 3) is None
        assert metrics.cleanupFailure("store_unavailable") is None
        assert SENTINEL not in str(metrics)

    def test_error_messages_never_contain_values(self) -> None:
        assert SENTINEL not in str(InvalidKeyError())
        assert REDIS_SENTINEL not in str(StorageUnavailableError())
        assert InvalidKeyError().args == ("Invalid identifier.",)
        assert re.fullmatch(r"[0-9a-f]{64}", BINDING_A) is not None
