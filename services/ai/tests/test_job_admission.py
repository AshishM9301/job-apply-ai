"""T-024B1: deterministic admission semantics, parity and Redis boundary."""

import asyncio
import functools
import json
from collections.abc import Callable, Coroutine
from typing import Any

import pytest

from storage import keys
from storage.admission import (
    AdmissionRequest,
    AdmissionResult,
    AdmissionUnavailable,
    MemoryAdmission,
    RedisAdmission,
    active_key,
    descriptor_key,
    idem_key,
    idempotency_hash,
    index_key,
    job_key,
)
from storage.purge import PurgeResult
from storage.ttl import (
    IDEMPOTENCY_TTL_SECONDS,
    RESULT_HARD_CAP_SECONDS,
    SESSION_JOBS_TTL_SECONDS,
)


def async_test[T](fn: Callable[..., Coroutine[Any, Any, T]]) -> Callable[..., T]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> T:
        return asyncio.run(fn(*args, **kwargs))

    return run


BINDING = "a" * 64
OTHER_BINDING = "e" * 64
DIGEST = "b" * 64
IP_BUCKET = "c" * 64
GLOBAL_BUCKET = "0" * 64
TOOL = "resume_analyzer"
HANDLE = "hdl_" + "1" * 64
JOB_ID = "job_" + "d" * 20
DAY_START = (1_700_000_000 // 86_400) * 86_400
WINDOW_END = DAY_START + 86_400


class Clock:
    def __init__(self, now: int = DAY_START + 100) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now


def make_rules(
    binding: str = BINDING,
    ip_bucket: str = IP_BUCKET,
    window_start: int = DAY_START,
    limits: tuple[int, int, int] = (20, 100, 1000),
) -> list[dict[str, object]]:
    return [
        {"key": f"rl:session-daily:{binding}:{window_start}", "limit": limits[0]},
        {"key": f"rl:ip-daily:{ip_bucket}:{window_start}", "limit": limits[1]},
        {"key": f"rl:global-daily:{GLOBAL_BUCKET}:{window_start}", "limit": limits[2]},
    ]


def make_descriptor(
    *,
    binding: str = BINDING,
    digest: str = DIGEST,
    idempotency_key: str = "synthetic_key_1",
    tool: str = TOOL,
    window_start: int = DAY_START,
    limits: tuple[int, int, int] = (20, 100, 1000),
    ip_bucket: str = IP_BUCKET,
) -> dict[str, Any]:
    return {
        "binding": binding,
        "digest": digest,
        "idempotencyKey": idempotency_key,
        "tool": tool,
        "rules": make_rules(binding, ip_bucket, window_start, limits),
        "windowStart": window_start,
        "windowEnd": window_start + 86_400,
    }


def make_request(**overrides: object) -> AdmissionRequest:
    values: dict[str, object] = {
        "handle": HANDLE,
        "binding": BINDING,
        "digest": DIGEST,
        "idempotency_key": "synthetic_key_1",
        "tool": TOOL,
        "job_id": JOB_ID,
        "active_cap": 2,
        "queue_cap": 16,
        "window": 30,
    }
    values.update(overrides)
    return AdmissionRequest(**values)  # type: ignore[arg-type]


async def stage(
    admission: MemoryAdmission,
    request: AdmissionRequest,
    ttl: int = 60,
    *,
    descriptor: dict[str, Any] | None = None,
) -> None:
    await admission.stage_descriptor(
        request.handle,
        descriptor
        if descriptor is not None
        else make_descriptor(
            binding=request.binding,
            digest=request.digest,
            idempotency_key=request.idempotency_key,
            tool=request.tool,
        ),
        ttl,
    )


@async_test
async def test_accept_charges_three_rules_once_and_enqueues() -> None:
    admission = MemoryAdmission(Clock())
    request = make_request()
    await stage(admission, request)
    result = await admission.admit(request)
    assert result.accepted and result.job_id == request.job_id
    state = await admission.state()
    assert state == {"counters": 3, "active": 1, "queue": 1, "jobs": 1, "stream": 1}
    replay = await admission.admit(request)
    assert replay.replay and not replay.accepted and replay.job_id == request.job_id
    assert await admission.state() == state


@async_test
async def test_exact_replay_uses_identity_not_candidate_job_id() -> None:
    clock = Clock(DAY_START + 100)
    admission = MemoryAdmission(clock)
    request = make_request()
    await stage(admission, request)
    accepted = await admission.admit(request)
    assert accepted.accepted
    clock.now += 120  # descriptor expired; idempotency record (600 s) still live
    retry = make_request(job_id="job_" + "9" * 24, handle="hdl_" + "8" * 64)
    replay = await admission.admit(retry)
    assert replay.replay and not replay.accepted
    assert replay.job_id == accepted.job_id
    assert (await admission.state())["counters"] == 3


@async_test
async def test_same_key_changed_input_is_rejected_without_writes() -> None:
    admission = MemoryAdmission(Clock())
    request = make_request()
    await stage(admission, request)
    await admission.admit(request)
    before = await admission.state()
    for changed in (
        make_request(digest="f" * 64, job_id="job_" + "e" * 20),
        make_request(tool="jd_analyzer", job_id="job_" + "e" * 20),
    ):
        result = await admission.admit(changed)
        assert result.code == "E_INPUT_INVALID"
        assert await admission.state() == before


@async_test
async def test_staged_identity_mismatch_does_not_consume_descriptor() -> None:
    mismatches: list[tuple[str, str, object]] = [
        ("tool", "tool", "jd_analyzer"),
        ("digest", "digest", "f" * 64),
        ("idempotency", "idempotency_key", "synthetic_other"),
        ("binding", "binding", OTHER_BINDING),
    ]
    for label, field, value in mismatches:
        admission = MemoryAdmission(Clock())
        descriptor = make_descriptor(**{field: value})  # type: ignore[arg-type]
        request = make_request()
        await stage(admission, request, descriptor=descriptor)
        denied = await admission.admit(request)
        assert denied.code == "E_HANDLE_INVALID", label
        assert (await admission.state())["counters"] == 0, label
        assert descriptor_key(request.handle) in admission._descriptors, label
        matching = make_request(**{field: value})  # type: ignore[arg-type]
        accepted = await admission.admit(matching)
        assert accepted.accepted, label


@async_test
async def test_missing_expired_and_mismatched_handle_never_write() -> None:
    admission = MemoryAdmission(Clock())
    missing = make_request()
    assert (await admission.admit(missing)).code == "E_HANDLE_INVALID"

    clock = Clock()
    admission = MemoryAdmission(clock)
    expired = make_request()
    await stage(admission, expired, ttl=5)
    clock.now += 6
    assert (await admission.admit(expired)).code == "E_HANDLE_INVALID"

    admission = MemoryAdmission(Clock())
    mismatched = make_request(binding=OTHER_BINDING)
    await stage(admission, mismatched)
    assert (await admission.admit(make_request())).code == "E_HANDLE_INVALID"
    assert (await admission.state())["counters"] == 0


@async_test
async def test_malformed_descriptor_is_rejected_and_not_consumed() -> None:
    admission = MemoryAdmission(Clock())
    bad_descriptors = [
        {},
        make_descriptor(window_start=DAY_START + 1),
        make_descriptor(window_start=DAY_START - 86_400),
        {**make_descriptor(), "rules": []},
        {**make_descriptor(), "rules": list(reversed(make_rules()))},
        {
            **make_descriptor(),
            "rules": [
                {"key": f"rl:session-daily:{'9' * 64}:{DAY_START}", "limit": 1},
                *make_rules()[1:],
            ],
        },
        {
            **make_descriptor(),
            "rules": [
                make_rules()[0],
                make_rules()[1],
                {"key": f"rl:global-daily:{'1' * 64}:{DAY_START}", "limit": 1},
            ],
        },
    ]
    for index, bad in enumerate(bad_descriptors):
        handle = f"hdl_{index + 1:064x}"
        await admission.stage_descriptor(handle, bad, 60)
        result = await admission.admit(make_request(handle=handle))
        assert result.code in {"E_UNAVAILABLE", "E_HANDLE_INVALID"}
        assert await admission.state() == {
            "counters": 0,
            "active": 0,
            "queue": 0,
            "jobs": 0,
            "stream": 0,
        }
        assert descriptor_key(handle) in admission._descriptors
        await admission.purge_binding(BINDING)
        admission._descriptors.pop(descriptor_key(handle), None)


@async_test
async def test_active_queue_caps_are_independent_and_live() -> None:
    clock = Clock(DAY_START + 100)
    admission = MemoryAdmission(clock)
    first = make_request(active_cap=1, queue_cap=2)
    await stage(admission, first)
    assert (await admission.admit(first)).accepted

    second = make_request(
        handle="hdl_" + "2" * 64,
        idempotency_key="synthetic_key_2",
        job_id="job_" + "2" * 20,
        active_cap=1,
        queue_cap=2,
    )
    await stage(admission, second)
    denied = await admission.admit(second)
    assert denied.code == "E_RATE_LIMITED"
    assert 1 <= denied.retry_after <= 60
    assert (await admission.state())["counters"] == 3
    assert descriptor_key(second.handle) in admission._descriptors

    # Queue depth is global; another binding still sees a full queue.
    other = make_request(
        handle="hdl_" + "3" * 64,
        binding=OTHER_BINDING,
        idempotency_key="synthetic_key_3",
        job_id="job_" + "3" * 20,
        active_cap=2,
        queue_cap=1,
    )
    await stage(admission, other)
    assert (await admission.admit(other)).code == "E_RATE_LIMITED"

    # Expired job records do not hold capacity and are pruned on acceptance.
    clock.now += RESULT_HARD_CAP_SECONDS
    queued = make_request(
        handle="hdl_" + "4" * 64,
        idempotency_key="synthetic_key_4",
        job_id="job_" + "4" * 20,
        active_cap=1,
        queue_cap=1,
    )
    await stage(admission, queued)
    accepted = await admission.admit(queued)
    assert accepted.accepted
    state = await admission.state()
    assert state == {"counters": 6, "active": 1, "queue": 1, "jobs": 1, "stream": 2}
    assert admission._queue == [queued.job_id]
    assert first.job_id not in admission._active[BINDING][0]


@async_test
async def test_daily_counter_expires_at_window_end_and_rolls_over() -> None:
    clock = Clock(WINDOW_END - 5)
    admission = MemoryAdmission(clock)
    first = make_request(
        handle="hdl_" + "5" * 64,
        idempotency_key="synthetic_key_5",
        job_id="job_" + "5" * 20,
    )
    await stage(
        admission,
        first,
        descriptor=make_descriptor(
            idempotency_key=first.idempotency_key, limits=(1, 100, 1000)
        ),
    )
    assert (await admission.admit(first)).accepted
    assert (await admission.state())["counters"] == 3

    # Still inside the old window: the recorded limit=1 blocks a second job.
    clock.now = WINDOW_END - 1
    second = make_request(
        handle="hdl_" + "6" * 64,
        idempotency_key="synthetic_key_6",
        job_id="job_" + "6" * 20,
    )
    await stage(
        admission,
        second,
        ttl=1,
        descriptor=make_descriptor(idempotency_key=second.idempotency_key, limits=(1, 100, 1000)),
    )
    assert (await admission.admit(second)).code == "E_RATE_LIMITED"
    assert (await admission.state())["counters"] == 3

    # At the UTC boundary old counters expire and the next window starts at 1.
    clock.now = WINDOW_END
    rollover = make_request(
        handle="hdl_" + "7" * 64,
        idempotency_key="synthetic_key_7",
        job_id="job_" + "7" * 20,
    )
    await stage(
        admission,
        rollover,
        descriptor=make_descriptor(
            idempotency_key=rollover.idempotency_key,
            window_start=WINDOW_END,
            limits=(100, 100, 1000),
        ),
    )
    accepted = await admission.admit(rollover)
    assert accepted.accepted
    assert (await admission.state())["counters"] == 3
    assert all(str(WINDOW_END) in key for key in admission._counters)


@async_test
async def test_retention_caps_distinguish_job_idem_and_session_index() -> None:
    clock = Clock(DAY_START + 100)
    admission = MemoryAdmission(clock)
    request = make_request()
    await stage(admission, request)
    await admission.admit(request)
    assert IDEMPOTENCY_TTL_SECONDS == 600
    assert admission._jobs[request.job_id][2] == clock.now + RESULT_HARD_CAP_SECONDS
    assert admission._idem[idem_key(BINDING, request.idempotency_key)][1] == (
        clock.now + IDEMPOTENCY_TTL_SECONDS
    )
    assert admission._session_jobs[BINDING][1] == clock.now + SESSION_JOBS_TTL_SECONDS
    clock.now += IDEMPOTENCY_TTL_SECONDS
    await admission.state()
    assert idem_key(BINDING, request.idempotency_key) not in admission._idem
    assert request.job_id in admission._jobs
    clock.now += RESULT_HARD_CAP_SECONDS - IDEMPOTENCY_TTL_SECONDS
    await admission.state()
    assert request.job_id not in admission._jobs


@async_test
async def test_release_and_bounded_purge_clear_queue_and_index() -> None:
    admission = MemoryAdmission(Clock())
    first = make_request(
        handle="hdl_" + "a" * 64,
        idempotency_key="synthetic_key_a",
        job_id="job_" + "a" * 20,
    )
    second = make_request(
        handle="hdl_" + "b" * 64,
        idempotency_key="synthetic_key_b",
        job_id="job_" + "b" * 20,
    )
    foreign = make_request(
        handle="hdl_" + "c" * 64,
        binding=OTHER_BINDING,
        idempotency_key="synthetic_key_c",
        job_id="job_" + "c" * 20,
    )
    for request in (first, second, foreign):
        await stage(admission, request)
        assert (await admission.admit(request)).accepted
    await admission.release_capacity(first.binding, first.job_id)
    assert (await admission.state())["active"] == 2
    assert (await admission.state())["queue"] == 2

    extra = make_request(
        handle="hdl_" + "d" * 64,
        idempotency_key="synthetic_key_d",
        job_id="job_" + "d" * 20,
    )
    await stage(admission, extra)
    partial = await admission.purge_binding(BINDING, max_keys=1)
    assert partial.complete is False
    assert await admission.state() == {
        "counters": 9,
        "active": 2,
        "queue": 2,
        "jobs": 3,
        "stream": 3,
    }
    partial2 = await admission.purge_binding(BINDING, max_keys=1)
    assert partial2.complete is False
    assert (await admission.state())["jobs"] == 2
    # Retry until complete; partial calls never report completion.
    result = partial2
    for _ in range(10):
        result = await admission.purge_binding(BINDING, max_keys=1)
        if result.complete:
            break
    assert result.complete is True
    state = await admission.state()
    assert state["jobs"] == 1 and state["active"] == 1 and state["queue"] == 1
    assert foreign.job_id in admission._queue
    assert first.job_id not in admission._queue and second.job_id not in admission._queue
    assert descriptor_key(extra.handle) not in admission._descriptors
    assert await admission.purge_binding(BINDING) == PurgeResult(deleted=0, complete=True)
    assert (await admission.admit(first)).code == "E_HANDLE_INVALID"


@async_test
async def test_purge_iteration_budget_interrupts_and_retry_completes() -> None:
    admission = MemoryAdmission(Clock())
    request = make_request(
        handle="hdl_" + "7" * 64,
        idempotency_key="synthetic_key_iter",
        job_id="job_" + "7" * 20,
    )
    await stage(admission, request)
    assert (await admission.admit(request)).accepted

    partial = await admission.purge_binding(
        BINDING, max_keys=500, max_iterations=1
    )
    assert partial.complete is False
    assert any(key.startswith(f"idem:{BINDING}:") for key in admission._idem)
    assert request.job_id not in admission._queue
    final = await admission.purge_binding(BINDING)
    assert final.complete is True
    assert not any(key.startswith(f"idem:{BINDING}:") for key in admission._idem)
    assert await admission.state() == {
        "counters": 3,
        "active": 0,
        "queue": 0,
        "jobs": 0,
        "stream": 1,
    }


@async_test
async def test_privacy_sentinels_never_appear_in_results_or_errors() -> None:
    sentinel = "SYNTHETIC_RAW_IP_198_51_100_77"
    admission = MemoryAdmission(Clock())
    request = make_request()
    await stage(admission, request)
    result = await admission.admit(request)
    assert sentinel not in str(result)
    assert sentinel not in str(await admission.state())
    error = AdmissionUnavailable()
    assert sentinel not in str(error) and str(error) == (
        "Admission storage is temporarily unavailable."
    )


class RecordingClient:
    def __init__(self, responses: list[object] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[tuple[str, int, tuple[object, ...]]] = []

    async def eval(self, script: str, numkeys: int, *keys_and_args: object) -> object:
        self.calls.append((script, numkeys, tuple(keys_and_args)))
        if not self.responses:
            raise AssertionError("unexpected eval call")
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


@async_test
async def test_redis_boundary_never_carries_descriptor_or_bucket_keys() -> None:
    sentinel_bucket = "f" * 64
    descriptor = make_descriptor(ip_bucket=sentinel_bucket)
    request = make_request()
    requests = [
        request,
        make_request(handle="hdl_" + "2" * 64, job_id="job_" + "2" * 20),
        make_request(handle="hdl_" + "3" * 64, job_id="job_" + "3" * 20),
        make_request(handle="hdl_" + "4" * 64, job_id="job_" + "4" * 20),
        make_request(handle="hdl_" + "5" * 64, job_id="job_" + "5" * 20),
    ]
    client = RecordingClient(
        responses=[
            ["ACCEPTED", request.job_id],
            ["REPLAY", request.job_id],
            ["REJECT", "E_RATE_LIMITED", "30"],
            ["REJECT", "E_INPUT_INVALID"],
            ["REJECT", "E_UNAVAILABLE"],
        ]
    )
    admission = RedisAdmission(client)
    expected_codes = ["accepted", "replay", "E_RATE_LIMITED", "E_INPUT_INVALID", "E_UNAVAILABLE"]
    results: list[AdmissionResult] = []
    for item, expected in zip(requests, expected_codes, strict=True):
        result = await admission.admit(item)
        results.append(result)
        assert (result.code or ("replay" if result.replay else "accepted")) == expected
        script, numkeys, data = client.calls[-1]
        assert isinstance(script, str) and "cjson.decode" in script
        assert numkeys == 8 and len(data) == 16
        keys_part = [str(value) for value in data[:8]]
        args_part = [str(value) for value in data[8:]]
        assert keys_part == [
            descriptor_key(item.handle),
            index_key(item.binding),
            keys.idempotency_key(
                item.binding, idempotency_hash(item.binding, item.idempotency_key)
            ),
            active_key(item.binding),
            "queue:jobs",
            job_key(item.job_id),
            keys.session_jobs_key(item.binding),
            "stream:jobs",
        ]
        assert args_part == [
            item.binding,
            item.digest,
            item.idempotency_key,
            item.tool,
            item.job_id,
            str(item.active_cap),
            str(item.queue_cap),
            str(item.window),
        ]
        joined = "\n".join([*keys_part, *args_part])
        for forbidden in (sentinel_bucket, "rl:", "rules", "windowStart", json.dumps(descriptor)):
            assert forbidden not in joined
        assert sentinel_bucket not in str(result) and "rl:" not in str(result)
    assert len(client.calls) == 5

    # state/release/purge also stay within fixed shapes
    client.responses = [[3, 1, 1, 1, 1], ["OK"], [0, 1]]
    assert (await admission.state())["counters"] == 3
    state_call = client.calls[5]
    assert state_call[1] == 0 and state_call[2] == ()
    await admission.release_capacity(BINDING, request.job_id)
    release_call = client.calls[6]
    assert release_call[1] == 2
    assert release_call[2] == (
        active_key(BINDING),
        "queue:jobs",
        request.job_id,
        BINDING,
    )
    purged = await admission.purge_binding(BINDING)
    assert purged.complete is True and purged.deleted == 0
    purge_call = client.calls[7]
    assert purge_call[1] == 4
    assert purge_call[2] == (
        index_key(BINDING),
        keys.session_jobs_key(BINDING),
        active_key(BINDING),
        "queue:jobs",
        BINDING,
        "500",
        "50",
    )
    assert len(client.calls) == 8


@async_test
async def test_redis_failure_paths_are_value_free_and_do_not_read_descriptor() -> None:
    sentinel = "SYNTHETIC_BUCKET_fedcba9876543210"
    request = make_request()

    failing = RecordingClient(
        responses=[RuntimeError(f"driver error {sentinel} rl:ip-daily:{sentinel} descriptor")]
    )
    with pytest.raises(AdmissionUnavailable) as raised:
        await RedisAdmission(failing).admit(request)
    assert sentinel not in str(raised.value)
    assert descriptor_key(request.handle) not in str(raised.value)
    assert len(failing.calls) == 1

    for response in (
        ["ACCEPTED", f"bad-{sentinel}"],
        ["REPLAY", f"bad-{sentinel}"],
        ["REJECT", f"E_{sentinel}"],
        ["UNKNOWN", sentinel],
        f"not-a-list-{sentinel}",
    ):
        malformed = RecordingClient([response, response, response, response])
        with pytest.raises(AdmissionUnavailable) as raised:
            await RedisAdmission(malformed).admit(request)
        assert sentinel not in str(raised.value)
        assert "rl:" not in str(raised.value)
    malformed_state = RecordingClient([["bad", sentinel]])
    with pytest.raises(AdmissionUnavailable) as raised:
        await RedisAdmission(malformed_state).state()
    assert sentinel not in str(raised.value)
    malformed_purge = RecordingClient([["bad", sentinel]])
    with pytest.raises(AdmissionUnavailable) as raised:
        await RedisAdmission(malformed_purge).purge_binding(BINDING)
    assert sentinel not in str(raised.value)
