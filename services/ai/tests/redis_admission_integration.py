"""T-024B1 isolated real-Redis integration suite (Redis 7.2, synthetic data).

Run explicitly against a dedicated Redis instance on an internal Docker network:

    APPLYSMART_TEST_REDIS_URL=redis://redis:6379/0 \
      /app/.venv/bin/pytest -q -p no:cacheprovider tests/redis_admission_integration.py

The test DB must be an invocation-created legacy Redis with persistence disabled.
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

import pytest
from redis.asyncio import Redis

from storage import keys
from storage.admission import (
    AdmissionRequest,
    AdmissionUnavailable,
    RedisAdmission,
    active_key,
    descriptor_key,
    idem_key,
    idempotency_hash,
    index_key,
    job_key,
)
from storage.purge import PurgeResult
from storage.ttl import PURGE_MAX_KEYS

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
QUEUE_KEY = "queue:jobs"
STREAM_KEY = "stream:jobs"
JOB_TTL = 1800
IDEM_TTL = 600
SESSION_JOBS_TTL = 86400


def async_test[T](fn: Callable[..., Coroutine[Any, Any, T]]) -> Callable[..., T]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> T:
        return asyncio.run(fn(*args, **kwargs))

    return run


def _client() -> Redis:
    assert REDIS_URL is not None
    return Redis.from_url(REDIS_URL, decode_responses=True)


def _handle() -> str:
    return f"hdl_{uuid.uuid4().hex}{uuid.uuid4().hex}"


def _job_id() -> str:
    return f"job_{uuid.uuid4().hex}"


def _request(
    *,
    handle: str | None = None,
    binding: str = BINDING,
    digest: str = DIGEST,
    idempotency_key: str | None = None,
    tool: str = TOOL,
    job_id: str | None = None,
    active_cap: int = 2,
    queue_cap: int = 16,
    window: int = 30,
) -> AdmissionRequest:
    return AdmissionRequest(
        handle=handle or _handle(),
        binding=binding,
        digest=digest,
        idempotency_key=idempotency_key or f"synthetic_{uuid.uuid4().hex[:16]}",
        tool=tool,
        job_id=job_id or _job_id(),
        active_cap=active_cap,
        queue_cap=queue_cap,
        window=window,
    )


async def _window(client: Redis) -> tuple[int, int]:
    # Use server TIME; wait only if the UTC day is about to roll over.
    seconds = int((await client.time())[0])
    day_start = seconds // 86400 * 86400
    if day_start + 86400 - seconds < 15:
        await asyncio.sleep(day_start + 86400 - seconds + 1)
        seconds = int((await client.time())[0])
        day_start = seconds // 86400 * 86400
    return day_start, day_start + 86400


def _descriptor(
    request: AdmissionRequest,
    window_start: int,
    *,
    limits: tuple[int, int, int] = (20, 100, 1000),
    ip_bucket: str = IP_BUCKET,
    digest: str | None = None,
    tool: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    return {
        "binding": request.binding,
        "digest": request.digest if digest is None else digest,
        "idempotencyKey": (
            request.idempotency_key if idempotency_key is None else idempotency_key
        ),
        "tool": request.tool if tool is None else tool,
        "rules": [
            {
                "key": f"rl:session-daily:{request.binding}:{window_start}",
                "limit": limits[0],
            },
            {"key": f"rl:ip-daily:{ip_bucket}:{window_start}", "limit": limits[1]},
            {"key": f"rl:global-daily:{GLOBAL_BUCKET}:{window_start}", "limit": limits[2]},
        ],
        "windowStart": window_start,
        "windowEnd": window_start + 86400,
    }


async def _stage(
    client: Redis,
    request: AdmissionRequest,
    window_start: int,
    *,
    limits: tuple[int, int, int] = (20, 100, 1000),
    ttl: int = 60,
    ip_bucket: str = IP_BUCKET,
) -> dict[str, Any]:
    descriptor = _descriptor(
        request, window_start, limits=limits, ip_bucket=ip_bucket
    )
    await _raw_stage(client, request.handle, descriptor, ttl)
    return descriptor


async def _raw_stage(
    client: Redis, handle: str, descriptor: object, ttl: int = 60
) -> None:
    key = f"admit:{handle}"
    raw = descriptor if isinstance(descriptor, str) else json.dumps(
        descriptor, separators=(",", ":")
    )
    await client.set(key, raw, ex=ttl)
    binding = descriptor.get("binding") if isinstance(descriptor, dict) else None
    if isinstance(binding, str) and len(binding) == 64:
        idx = f"admit:idx:{binding}"
        await client.sadd(idx, key)
        current = await client.ttl(idx)
        if current < ttl:
            await client.expire(idx, ttl)


async def _dump(client: Redis) -> dict[str, Any]:
    """Type-aware snapshot of every key in the dedicated test DB."""
    snapshot: dict[str, Any] = {}
    for raw_key in sorted(await client.keys("*")):
        key = str(raw_key)
        kind = str(await client.type(key))
        if kind == "string":
            snapshot[key] = (kind, await client.get(key))
        elif kind == "set":
            snapshot[key] = (kind, sorted(str(item) for item in await client.smembers(key)))
        elif kind == "list":
            snapshot[key] = (kind, [str(item) for item in await client.lrange(key, 0, -1)])
        elif kind == "stream":
            entries = await client.xrange(key)
            snapshot[key] = (kind, entries)
        elif kind == "hash":
            snapshot[key] = (kind, await client.hgetall(key))
        else:
            snapshot[key] = (kind, None)
    return snapshot


class Recorder:
    def __init__(self, inner: Redis) -> None:
        self.inner = inner
        self.calls: list[tuple[str, int, tuple[str, ...]]] = []

    async def eval(self, script: str, numkeys: int, *keys_and_args: object) -> Any:
        self.calls.append((script, numkeys, tuple(str(item) for item in keys_and_args)))
        return await self.inner.eval(script, numkeys, *keys_and_args)


@async_test
async def test_real_accept_replay_conflict_exact_state_and_boundary() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start, window_end = await _window(client)
        sentinel_bucket = "d" * 64
        request = _request(idempotency_key="synthetic_key_1")
        descriptor = await _stage(
            client, request, window_start, ip_bucket=sentinel_bucket
        )
        recorder = Recorder(client)
        admission = RedisAdmission(recorder)
        accepted = await admission.admit(request)
        assert accepted.accepted and accepted.job_id == request.job_id
        assert len(recorder.calls) == 1
        script, numkeys, data = recorder.calls[0]
        assert "cjson.decode" in script
        assert numkeys == 8
        assert len(data) == 16
        expected_keys = [
            descriptor_key(request.handle),
            index_key(request.binding),
            keys.idempotency_key(
                request.binding, idempotency_hash(request.binding, request.idempotency_key)
            ),
            active_key(request.binding),
            QUEUE_KEY,
            job_key(request.job_id),
            keys.session_jobs_key(request.binding),
            STREAM_KEY,
        ]
        assert data[:8] == tuple(expected_keys)
        assert data[8:] == (
            request.binding,
            request.digest,
            request.idempotency_key,
            request.tool,
            request.job_id,
            str(request.active_cap),
            str(request.queue_cap),
            str(request.window),
        )
        crossed = "\n".join([*data[:8], *data[8:]])
        for forbidden in (
            sentinel_bucket,
            "rl:",
            "rules",
            "windowStart",
            json.dumps(descriptor, separators=(",", ":")),
        ):
            assert forbidden not in crossed
        assert sentinel_bucket not in str(accepted) and "rl:" not in str(accepted)

        assert await client.exists(descriptor_key(request.handle)) == 0
        assert await client.exists(index_key(request.binding)) == 0
        rules = descriptor["rules"]
        assert isinstance(rules, list)
        now = int((await client.time())[0])
        for rule in rules:
            rule_key = str(rule["key"])
            assert await client.get(rule_key) == "1"
            ttl = await client.ttl(rule_key)
            assert 0 < ttl <= window_end - now
            expire_at_ms = int(await client.execute_command("PEXPIRETIME", rule_key))
            assert abs(expire_at_ms - window_end * 1000) <= 3000
        job_payload = json.loads(str(await client.get(job_key(request.job_id))))
        assert job_payload["schemaVersion"] == "1.0.0"
        assert job_payload["jobId"] == request.job_id
        assert job_payload["sessionBinding"] == request.binding
        assert job_payload["state"] == "queued"
        assert job_payload["tool"] == request.tool
        assert job_payload["progress"] == 0
        assert job_payload["phase"] == "queued"
        assert job_payload["cancelRequested"] is False
        assert isinstance(job_payload["createdAt"], int)
        assert isinstance(job_payload["updatedAt"], int)
        assert job_payload["expiresAt"] == job_payload["createdAt"] + JOB_TTL
        assert 0 < await client.ttl(job_key(request.job_id)) <= JOB_TTL
        assert await client.smembers(active_key(request.binding)) == {request.job_id}
        assert 0 < await client.ttl(active_key(request.binding)) <= JOB_TTL
        assert await client.lrange(QUEUE_KEY, 0, -1) == [request.job_id]
        assert 0 < await client.ttl(QUEUE_KEY) <= JOB_TTL
        assert await client.smembers(keys.session_jobs_key(request.binding)) == {
            request.job_id
        }
        assert 0 < await client.ttl(keys.session_jobs_key(request.binding)) <= SESSION_JOBS_TTL
        identity_key = keys.idempotency_key(
            request.binding, idempotency_hash(request.binding, request.idempotency_key)
        )
        identity = json.loads(str(await client.get(identity_key)))
        assert identity == {
            "binding": request.binding,
            "digest": request.digest,
            "idempotencyKey": request.idempotency_key,
            "jobId": request.job_id,
            "tool": request.tool,
        }
        assert 0 < await client.ttl(identity_key) <= IDEM_TTL
        entries = await client.xrange(STREAM_KEY)
        assert len(entries) == 1
        assert entries[0][1]["jobId"] == request.job_id
        assert await admission.state() == {
            "counters": 3,
            "active": 1,
            "queue": 1,
            "jobs": 1,
            "stream": 1,
        }

        before = await _dump(client)
        # Exact replay with a new candidate job ID and missing handle succeeds.
        retry = _request(
            binding=request.binding,
            digest=request.digest,
            idempotency_key=request.idempotency_key,
            tool=request.tool,
        )
        replayed = await admission.admit(retry)
        assert replayed.replay and not replayed.accepted
        assert replayed.job_id == request.job_id
        assert await _dump(client) == before
        # Changed digest or tool under the same key is rejected without writes.
        for changed in (
            _request(
                binding=request.binding,
                digest="f" * 64,
                idempotency_key=request.idempotency_key,
                tool=request.tool,
            ),
            _request(
                binding=request.binding,
                digest=request.digest,
                idempotency_key=request.idempotency_key,
                tool="jd_analyzer",
            ),
        ):
            conflict = await admission.admit(changed)
            assert conflict.code == "E_INPUT_INVALID"
            assert await _dump(client) == before
        for call in recorder.calls:
            assert sentinel_bucket not in "\n".join(call[2])
            assert "rl:" not in "\n".join(call[2])
            assert "rules" not in "\n".join(call[2])
    finally:
        await client.aclose()


@async_test
async def test_real_handle_identity_expiry_and_malformed_descriptors() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start, window_end = await _window(client)
        admission = RedisAdmission(client)
        missing = _request()
        assert (await admission.admit(missing)).code == "E_HANDLE_INVALID"
        assert await _dump(client) == {}

        expiring = _request()
        await _stage(client, expiring, window_start, ttl=1)
        await asyncio.sleep(1.2)
        assert (await admission.admit(expiring)).code == "E_HANDLE_INVALID"
        assert await _dump(client) == {}

        mismatched = _request(idempotency_key="synthetic_key_match")
        await _stage(client, mismatched, window_start)
        before = await _dump(client)
        for wrong in (
            _request(
                handle=mismatched.handle,
                binding=mismatched.binding,
                digest="e" * 64,
                idempotency_key=mismatched.idempotency_key,
                tool=mismatched.tool,
            ),
            _request(
                handle=mismatched.handle,
                binding=mismatched.binding,
                digest=mismatched.digest,
                idempotency_key=mismatched.idempotency_key,
                tool="jd_analyzer",
            ),
            _request(
                handle=mismatched.handle,
                binding=mismatched.binding,
                digest=mismatched.digest,
                idempotency_key="synthetic_other_key",
                tool=mismatched.tool,
            ),
            _request(
                handle=mismatched.handle,
                binding=OTHER_BINDING,
                digest=mismatched.digest,
                idempotency_key=mismatched.idempotency_key,
                tool=mismatched.tool,
            ),
        ):
            denied = await admission.admit(wrong)
            assert denied.code == "E_HANDLE_INVALID"
            assert await _dump(client) == before
        accepted = await admission.admit(mismatched)
        assert accepted.accepted

        # Expired and malformed windows and rule structures fail closed.
        for bad_window in (window_start - 86400, window_start + 86400):
            request = _request()
            bad = _descriptor(request, bad_window)
            await _raw_stage(client, request.handle, bad)
            snapshot = await _dump(client)
            result = await admission.admit(request)
            assert result.code == "E_HANDLE_INVALID"
            assert await _dump(client) == snapshot
            await client.flushdb()

        request = _request()
        malformed = _descriptor(request, window_start)
        malformed["rules"] = list(reversed(malformed["rules"]))  # type: ignore[arg-type]
        await _raw_stage(client, request.handle, malformed)
        snapshot = await _dump(client)
        result = await admission.admit(request)
        assert result.code == "E_UNAVAILABLE"
        assert await _dump(client) == snapshot
        await client.flushdb()

        request = _request()
        bad_bucket = _descriptor(request, window_start)
        bad_bucket["rules"][1]["key"] = f"rl:ip-daily:not-hex:{window_start}"  # type: ignore[index]
        await _raw_stage(client, request.handle, bad_bucket)
        snapshot = await _dump(client)
        result = await admission.admit(request)
        assert result.code == "E_UNAVAILABLE"
        assert await _dump(client) == snapshot

        request = _request()
        wrong_session_bucket = _descriptor(request, window_start)
        wrong_session_bucket["rules"][0]["key"] = (  # type: ignore[index]
            f"rl:session-daily:{'9' * 64}:{window_start}"
        )
        await _raw_stage(client, request.handle, wrong_session_bucket)
        snapshot = await _dump(client)
        result = await admission.admit(request)
        assert result.code == "E_UNAVAILABLE"
        assert await _dump(client) == snapshot
        assert window_end > window_start
    finally:
        await client.aclose()


@async_test
async def test_real_rule_limit_expiry_and_counter_window_policy() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start, window_end = await _window(client)
        admission = RedisAdmission(client)
        first = _request(idempotency_key="synthetic_limit_1")
        descriptor = await _stage(
            client, first, window_start, limits=(1, 100, 1000)
        )
        assert (await admission.admit(first)).accepted
        second = _request(idempotency_key="synthetic_limit_2")
        await _stage(client, second, window_start, limits=(1, 100, 1000))
        before = await _dump(client)
        denied = await admission.admit(second)
        assert denied.code == "E_RATE_LIMITED"
        assert 1 <= denied.retry_after <= 60
        assert await _dump(client) == before
        assert await client.exists(descriptor_key(second.handle)) == 1
        assert await client.xlen(STREAM_KEY) == 1
        assert await admission.state() == {
            "counters": 3,
            "active": 1,
            "queue": 1,
            "jobs": 1,
            "stream": 1,
        }
        rules = descriptor["rules"]
        now = int((await client.time())[0])
        for rule in rules:
            rule_key = str(rule["key"])
            assert 0 < await client.ttl(rule_key) <= window_end - now
            expire_at_ms = int(await client.execute_command("PEXPIRETIME", rule_key))
            assert abs(expire_at_ms - window_end * 1000) <= 3000

        # Simulate the recorded window-end expiry on dedicated synthetic counters.
        for rule in rules:
            await client.pexpire(str(rule["key"]), 250)
        await asyncio.sleep(0.4)
        accepted = await admission.admit(second)
        assert accepted.accepted
        for rule in rules:
            rule_key = str(rule["key"])
            assert await client.get(rule_key) == "1"
            expire_at_ms = int(await client.execute_command("PEXPIRETIME", rule_key))
            assert abs(expire_at_ms - window_end * 1000) <= 3000
        assert await admission.state() == {
            "counters": 3,
            "active": 2,
            "queue": 2,
            "jobs": 2,
            "stream": 2,
        }
    finally:
        await client.aclose()


@async_test
async def test_real_expiry_live_capacity_release_and_queue_scope() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start, _ = await _window(client)
        admission = RedisAdmission(client)
        first = _request(active_cap=1, queue_cap=1)
        await _stage(client, first, window_start)
        assert (await admission.admit(first)).accepted
        second = _request(active_cap=1, queue_cap=1)
        await _stage(client, second, window_start)
        before = await _dump(client)
        denied = await admission.admit(second)
        assert denied.code == "E_RATE_LIMITED"
        assert await _dump(client) == before

        # Expire the first job record only; stale active/queue members remain.
        await client.pexpire(job_key(first.job_id), 60)
        await asyncio.sleep(0.2)
        accepted = await admission.admit(second)
        assert accepted.accepted
        assert await client.smembers(active_key(BINDING)) == {second.job_id}
        assert await client.lrange(QUEUE_KEY, 0, -1) == [second.job_id]
        assert await admission.state() == {
            "counters": 6,
            "active": 1,
            "queue": 1,
            "jobs": 1,
            "stream": 2,
        }

        # Queue depth is global while active capacity is per binding.
        other = _request(binding=OTHER_BINDING, active_cap=2, queue_cap=1)
        await _stage(client, other, window_start)
        assert (await admission.admit(other)).code == "E_RATE_LIMITED"
        await admission.release_capacity(BINDING, second.job_id)
        assert await client.smembers(active_key(BINDING)) == set()
        assert await client.lrange(QUEUE_KEY, 0, -1) == []
        assert await client.exists(job_key(second.job_id)) == 1
        assert (await admission.admit(other)).accepted
        blocker = _request(binding=OTHER_BINDING, active_cap=1, queue_cap=16)
        await _stage(client, blocker, window_start)
        assert (await admission.admit(blocker)).code == "E_RATE_LIMITED"
        state = await admission.state()
        assert state["active"] == 1 and state["queue"] == 1 and state["jobs"] == 2
    finally:
        await client.aclose()


@async_test
async def test_real_fail_closed_atomicity_matrix_preserves_all_state() -> None:
    client = _client()
    try:
        window_start, _ = await _window(client)

        async def run_case(
            label: str,
            corrupt: Callable[[Redis, AdmissionRequest, dict[str, Any]], Coroutine[Any, Any, None]],
            expected: str,
            *,
            with_baseline: bool = False,
            descriptor_override: object | None = None,
        ) -> None:
            await client.flushdb()
            if with_baseline:
                base = _request()
                await _stage(client, base, window_start)
                assert (await RedisAdmission(client).admit(base)).accepted
            request = _request()
            if descriptor_override is not None:
                await _raw_stage(client, request.handle, descriptor_override)
            else:
                await _stage(client, request, window_start)
            descriptor = _descriptor(request, window_start)
            await corrupt(client, request, descriptor)
            before = await _dump(client)
            result = await RedisAdmission(client).admit(request)
            after = await _dump(client)
            assert result.accepted is False, label
            assert result.code == expected, label
            assert after == before, label
            assert await client.exists(descriptor_key(request.handle)) >= 1 or label.startswith(
                "descriptor_wrong_type"
            ), label

        async def corrupt_descriptor_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.delete(descriptor_key(request.handle))
            await redis.lpush(descriptor_key(request.handle), "synthetic")

        async def corrupt_descriptor_json(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.set(descriptor_key(request.handle), "{not-json")

        async def corrupt_descriptor_rules(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            bad = _descriptor(request, window_start)
            bad["rules"] = [{"key": "rl:invalid", "limit": 1}]
            await redis.set(descriptor_key(request.handle), json.dumps(bad))

        async def corrupt_idem_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.hset(idem_key(request.binding, request.idempotency_key), "x", "y")

        async def corrupt_idem_json(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.set(idem_key(request.binding, request.idempotency_key), "{bad")

        async def corrupt_idem_fields(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.set(
                idem_key(request.binding, request.idempotency_key),
                json.dumps({"binding": request.binding}),
            )

        async def corrupt_job_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.lpush(job_key(request.job_id), "synthetic")

        async def corrupt_job_collision(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.set(job_key(request.job_id), "existing")

        async def corrupt_active_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.set(active_key(request.binding), "synthetic")

        async def corrupt_active_member(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.sadd(active_key(request.binding), "not-a-job-id")

        async def corrupt_active_job_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            member = _job_id()
            await redis.sadd(active_key(request.binding), member)
            await redis.lpush(job_key(member), "synthetic")

        async def corrupt_queue_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.set(QUEUE_KEY, "synthetic")

        async def corrupt_queue_member(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.lpush(QUEUE_KEY, "not-a-job-id")

        async def corrupt_queue_job_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            member = _job_id()
            await redis.lpush(QUEUE_KEY, member)
            await redis.lpush(job_key(member), "synthetic")

        async def corrupt_session_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.set(keys.session_jobs_key(request.binding), "synthetic")

        async def corrupt_stream_type(
            redis: Redis, request: AdmissionRequest, _: dict[str, Any]
        ) -> None:
            await redis.set(STREAM_KEY, "synthetic")

        async def corrupt_counter_type(
            redis: Redis, request: AdmissionRequest, descriptor: dict[str, Any]
        ) -> None:
            await redis.hset(str(descriptor["rules"][0]["key"]), "x", "y")

        def make_counter_value_case(value: str) -> Callable[..., Coroutine[Any, Any, None]]:
            async def corrupt_value(
                redis: Redis, request: AdmissionRequest, descriptor: dict[str, Any]
            ) -> None:
                await redis.set(str(descriptor["rules"][0]["key"]), value)

            return corrupt_value

        cases: list[
            tuple[str, Callable[..., Coroutine[Any, Any, None]], str, bool, object | None]
        ] = [
            ("descriptor_wrong_type", corrupt_descriptor_type, "E_UNAVAILABLE", False, None),
            ("descriptor_json", corrupt_descriptor_json, "E_UNAVAILABLE", False, None),
            ("descriptor_rules", corrupt_descriptor_rules, "E_UNAVAILABLE", False, None),
            ("idem_type", corrupt_idem_type, "E_UNAVAILABLE", False, None),
            ("idem_json", corrupt_idem_json, "E_UNAVAILABLE", False, None),
            ("idem_fields", corrupt_idem_fields, "E_UNAVAILABLE", False, None),
            ("job_type", corrupt_job_type, "E_UNAVAILABLE", False, None),
            ("job_collision", corrupt_job_collision, "E_INPUT_INVALID", False, None),
            ("active_type", corrupt_active_type, "E_UNAVAILABLE", False, None),
            ("active_member", corrupt_active_member, "E_UNAVAILABLE", False, None),
            ("active_job_type", corrupt_active_job_type, "E_UNAVAILABLE", False, None),
            ("queue_type", corrupt_queue_type, "E_UNAVAILABLE", False, None),
            ("queue_member", corrupt_queue_member, "E_UNAVAILABLE", False, None),
            ("queue_job_type", corrupt_queue_job_type, "E_UNAVAILABLE", False, None),
            ("session_type", corrupt_session_type, "E_UNAVAILABLE", False, None),
            ("stream_type", corrupt_stream_type, "E_UNAVAILABLE", False, None),
            ("counter_type", corrupt_counter_type, "E_UNAVAILABLE", False, None),
        ]
        for value in ("abc", "1.5", "-1", "01", " 1", "1e2", "9" * 19):
            cases.append(
                (
                    f"counter_value_{value.strip()}",
                    make_counter_value_case(value),
                    "E_UNAVAILABLE",
                    False,
                    None,
                )
            )
        # Verify no writes even when baseline counters/jobs/stream already exist.
        cases.extend(
            [
                ("baseline_descriptor_json", corrupt_descriptor_json, "E_UNAVAILABLE", True, None),
                ("baseline_stream_type", corrupt_stream_type, "E_UNAVAILABLE", True, None),
                ("baseline_queue_type", corrupt_queue_type, "E_UNAVAILABLE", True, None),
                ("baseline_active_type", corrupt_active_type, "E_UNAVAILABLE", True, None),
                ("baseline_session_type", corrupt_session_type, "E_UNAVAILABLE", True, None),
            ]
        )
        for label, corrupt, expected, with_baseline, override in cases:
            await run_case(
                label,
                corrupt,
                expected,
                with_baseline=with_baseline,
                descriptor_override=override,
            )
    finally:
        await client.aclose()


@async_test
async def test_real_concurrency_capacity_replay_and_conflict() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start, _ = await _window(client)
        admission = RedisAdmission(client)
        requests = [_request(active_cap=2, queue_cap=10) for _ in range(5)]
        for item in requests:
            await _stage(client, item, window_start)
        results = await asyncio.gather(*(admission.admit(item) for item in requests))
        accepted = [item for item in requests if results[requests.index(item)].accepted]
        rejected = [item for item in requests if not results[requests.index(item)].accepted]
        assert len(accepted) == 2 and len(rejected) == 3
        assert all(
            results[requests.index(item)].code == "E_RATE_LIMITED" for item in rejected
        )
        assert await admission.state() == {
            "counters": 6,
            "active": 2,
            "queue": 2,
            "jobs": 2,
            "stream": 2,
        }
        for item in accepted:
            assert await client.exists(descriptor_key(item.handle)) == 0
        for item in rejected:
            assert await client.exists(descriptor_key(item.handle)) == 1
        queue = await client.lrange(QUEUE_KEY, 0, -1)
        assert sorted(queue) == sorted(item.job_id for item in accepted)
        entries = await client.xrange(STREAM_KEY)
        assert sorted(entry[1]["jobId"] for entry in entries) == sorted(
            item.job_id for item in accepted
        )

        # Concurrent identical requests: exactly one accepted, the rest replay.
        await client.flushdb()
        original = _request(active_cap=2, queue_cap=10)
        await _stage(client, original, window_start)
        duplicates = [
            _request(
                handle=original.handle,
                binding=original.binding,
                digest=original.digest,
                idempotency_key=original.idempotency_key,
                tool=original.tool,
                active_cap=2,
                queue_cap=10,
            )
            for _ in range(5)
        ]
        dup_results = await asyncio.gather(*(admission.admit(item) for item in duplicates))
        assert sum(1 for result in dup_results if result.accepted) == 1
        first_job = next(result.job_id for result in dup_results if result.accepted)
        assert all(
            result.job_id == first_job for result in dup_results if not result.accepted
        )
        assert all(result.replay for result in dup_results if not result.accepted)
        assert await admission.state() == {
            "counters": 3,
            "active": 1,
            "queue": 1,
            "jobs": 1,
            "stream": 1,
        }

        # Concurrent conflicting identity: one wins, the other is rejected.
        await client.flushdb()
        conflict_a = _request(
            digest="1" * 64, idempotency_key="synthetic_conflict_key", active_cap=2
        )
        conflict_b = _request(
            digest="2" * 64,
            idempotency_key="synthetic_conflict_key",
            binding=conflict_a.binding,
            active_cap=2,
        )
        await _stage(client, conflict_a, window_start)
        await _stage(client, conflict_b, window_start)
        conflict_results = await asyncio.gather(
            admission.admit(conflict_a), admission.admit(conflict_b)
        )
        assert sum(1 for result in conflict_results if result.accepted) == 1
        loser = next(result for result in conflict_results if not result.accepted)
        assert loser.code == "E_INPUT_INVALID"
        assert await admission.state() == {
            "counters": 3,
            "active": 1,
            "queue": 1,
            "jobs": 1,
            "stream": 1,
        }
    finally:
        await client.aclose()


@async_test
async def test_real_bounded_purge_interruption_retry_and_foreign_isolation() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start, _ = await _window(client)
        admission = RedisAdmission(client)
        foreign = _request(binding=OTHER_BINDING, active_cap=10, queue_cap=16)
        first = _request(active_cap=10, queue_cap=16)
        second = _request(active_cap=10, queue_cap=16)
        extra = _request(active_cap=10, queue_cap=16)
        for item in (foreign, first, second):
            await _stage(client, item, window_start)
            assert (await admission.admit(item)).accepted
            await client.set(
                keys.job_input_key(item.job_id), "synthetic-input", ex=JOB_TTL
            )
            await client.set(
                keys.job_result_key(item.job_id), "synthetic-result", ex=JOB_TTL
            )
        await _stage(client, extra, window_start)
        stream_before = await client.xrange(STREAM_KEY)

        partial_results: list[PurgeResult] = []
        final = PurgeResult(deleted=0, complete=False)
        for _ in range(12):
            final = await admission.purge_binding(BINDING, max_keys=1)
            partial_results.append(final)
            if final.complete:
                break
            # Never report completion while surviving binding state exists.
            remaining = await client.exists(
                index_key(BINDING),
                keys.session_jobs_key(BINDING),
                active_key(BINDING),
            )
            assert remaining >= 1 or final.complete is False
        assert len(partial_results) >= 2
        assert all(not result.complete for result in partial_results[:-1])
        assert final.complete is True
        assert await client.exists(
            descriptor_key(extra.handle),
            index_key(BINDING),
            keys.session_jobs_key(BINDING),
            active_key(BINDING),
            job_key(first.job_id),
            job_key(second.job_id),
            keys.job_input_key(first.job_id),
            keys.job_result_key(second.job_id),
        ) == 0
        idem_pattern = f"idem:{BINDING}:*"
        assert await client.keys(idem_pattern) == []
        assert await client.lrange(QUEUE_KEY, 0, -1) == [foreign.job_id]
        assert await client.exists(
            job_key(foreign.job_id),
            keys.job_input_key(foreign.job_id),
            keys.job_result_key(foreign.job_id),
        ) == 3
        assert await client.smembers(active_key(OTHER_BINDING)) == {foreign.job_id}
        assert await client.smembers(keys.session_jobs_key(OTHER_BINDING)) == {
            foreign.job_id
        }
        assert await client.xrange(STREAM_KEY) == stream_before
        assert await admission.purge_binding(BINDING) == PurgeResult(0, True)
        assert (await admission.admit(first)).code == "E_HANDLE_INVALID"
        assert (await admission.admit(second)).code == "E_HANDLE_INVALID"
        replay = await admission.admit(foreign)
        assert replay.replay and replay.job_id == foreign.job_id

        # A wrong-type purge target fails closed before any deletion.
        await client.set(active_key(BINDING), "synthetic-wrong-type")
        before = await _dump(client)
        with pytest.raises(AdmissionUnavailable):
            await admission.purge_binding(BINDING)
        assert await _dump(client) == before
    finally:
        await client.aclose()


@async_test
async def test_real_purge_iteration_budget_interrupts_and_retry_completes() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start, _ = await _window(client)
        admission = RedisAdmission(client)
        request = _request(active_cap=2, queue_cap=16)
        await _stage(client, request, window_start)
        assert (await admission.admit(request)).accepted
        await client.set(keys.job_input_key(request.job_id), "synthetic-input", ex=JOB_TTL)
        await client.set(keys.job_result_key(request.job_id), "synthetic-result", ex=JOB_TTL)
        partial = await admission.purge_binding(
            BINDING, max_keys=PURGE_MAX_KEYS, max_iterations=1
        )
        assert partial.complete is False
        binding_keys = await client.exists(
            index_key(BINDING),
            keys.session_jobs_key(BINDING),
            active_key(BINDING),
            job_key(request.job_id),
            keys.job_input_key(request.job_id),
            keys.job_result_key(request.job_id),
        )
        idem_keys = await client.keys(f"idem:{BINDING}:*")
        assert binding_keys + len(idem_keys) >= 1
        final = await admission.purge_binding(BINDING)
        assert final.complete is True
        assert await client.exists(
            index_key(BINDING),
            keys.session_jobs_key(BINDING),
            active_key(BINDING),
            job_key(request.job_id),
            keys.job_input_key(request.job_id),
            keys.job_result_key(request.job_id),
        ) == 0
        assert await client.keys(f"idem:{BINDING}:*") == []
        assert await client.xlen(STREAM_KEY) == 1
    finally:
        await client.aclose()


@async_test
async def test_real_purge_admission_race_never_resurrects_work() -> None:
    client = _client()
    try:
        window_start, _ = await _window(client)
        admission = RedisAdmission(client)
        outcome_counts = {"accepted": 0, "rejected": 0}
        for index in range(12):
            await client.flushdb()
            request = _request(active_cap=2, queue_cap=16)
            await _stage(client, request, window_start)
            if index % 2 == 0:
                admit_result, purge_result = await asyncio.gather(
                    admission.admit(request), admission.purge_binding(BINDING)
                )
            else:
                purge_result, admit_result = await asyncio.gather(
                    admission.purge_binding(BINDING), admission.admit(request)
                )
            assert admit_result.accepted or admit_result.code == "E_HANDLE_INVALID"
            assert purge_result.complete is True
            outcome_counts["accepted" if admit_result.accepted else "rejected"] += 1
            assert await client.exists(
                descriptor_key(request.handle),
                index_key(BINDING),
                keys.session_jobs_key(BINDING),
                active_key(BINDING),
                job_key(request.job_id),
            ) == 0
            assert await client.lrange(QUEUE_KEY, 0, -1) == []
            assert await client.keys(f"idem:{BINDING}:*") == []
            stream_entries = await client.xrange(STREAM_KEY)
            if admit_result.accepted:
                assert len(stream_entries) == 1
            else:
                assert stream_entries == []
            # A stale handle/retry after successful purge cannot resurrect work.
            retry = _request(
                handle=request.handle,
                binding=request.binding,
                digest=request.digest,
                idempotency_key=request.idempotency_key,
                tool=request.tool,
            )
            stale = await admission.admit(retry)
            assert not stale.accepted and stale.job_id is None
            assert await client.exists(job_key(request.job_id)) == 0
        assert sum(outcome_counts.values()) == 12
        assert outcome_counts["accepted"] + outcome_counts["rejected"] == 12
    finally:
        await client.aclose()


@async_test
async def test_real_privacy_boundary_on_failures_and_driver_errors() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start, _ = await _window(client)
        sentinel_bucket = "deadbeef" * 8
        request = _request(idempotency_key="synthetic_privacy_key")
        await _stage(client, request, window_start, ip_bucket=sentinel_bucket)
        recorder = Recorder(client)
        admission = RedisAdmission(recorder)
        accepted = await admission.admit(request)
        assert accepted.accepted
        replay = await admission.admit(
            _request(
                handle=request.handle,
                binding=request.binding,
                digest=request.digest,
                idempotency_key=request.idempotency_key,
                tool=request.tool,
            )
        )
        assert replay.replay
        for call in recorder.calls:
            joined = "\n".join(call[2])
            assert sentinel_bucket not in joined
            assert "rl:" not in joined
            assert "rules" not in joined
        assert sentinel_bucket not in str(accepted)
        assert sentinel_bucket not in str(replay)

        await client.flushdb()
        bad = _request(idempotency_key="synthetic_privacy_failure")
        await _stage(client, bad, window_start, ip_bucket=sentinel_bucket)
        await client.set(STREAM_KEY, "wrong-type")
        failed_result = await admission.admit(bad)
        assert failed_result.code == "E_UNAVAILABLE"
        last_call = recorder.calls[-1]
        assert sentinel_bucket not in "\n".join(last_call[2])
        assert sentinel_bucket not in str(failed_result)
        snapshot = await _dump(client)

        class RaisingRecorder:
            async def eval(self, script: str, numkeys: int, *keys_and_args: object) -> Any:
                raise RuntimeError(
                    f"SYNTHETIC_DRIVER_ERROR {sentinel_bucket} rl:ip-daily:{sentinel_bucket}"
                )

        with pytest.raises(AdmissionUnavailable) as raised:
            await RedisAdmission(RaisingRecorder()).admit(bad)
        assert sentinel_bucket not in str(raised.value)
        assert "rl:" not in str(raised.value)
        assert await _dump(client) == snapshot
    finally:
        await client.aclose()
