"""T-024 isolated real-Redis private job API integration (synthetic data).

Run explicitly against an invocation-created Redis 7.2 instance:

    APPLYSMART_TEST_REDIS_URL=redis://redis:6379/0 \
      /app/.venv/bin/pytest -q -p no:cacheprovider tests/redis_job_api_integration.py
"""

from __future__ import annotations

import asyncio
import functools
import json
import os
import time
from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import pytest
from redis.asyncio import Redis

from api.main import create_app
from config.settings import Settings
from security.canonical import compute_signature
from security.nonce import InMemoryNonceStore
from storage import keys
from storage.jobs import RedisJobApiStore
from storage.worker import RedisWorkerStore
from workers.worker import JournalWorker, WorkerConfig

REDIS_URL = os.environ.get("APPLYSMART_TEST_REDIS_URL")

pytestmark = pytest.mark.skipif(
    not REDIS_URL,
    reason="requires APPLYSMART_TEST_REDIS_URL on an isolated real Redis 7.2",
)

SIGNING_KEY = "test-vector-secret-0123456789abcdef"
NOW = 1_700_000_000
BINDING = "a" * 64
OTHER_BINDING = "e" * 64
DIGEST = "b" * 64
IP_BUCKET = "c" * 64
GLOBAL_BUCKET = "0" * 64
TOOL = "resume_analyzer"
INPUT_SENTINEL = "SYNTHETIC_REDIS_API_INPUT_DO_NOT_RETURN"


def async_test[T](fn: Callable[..., Coroutine[Any, Any, T]]) -> Callable[..., T]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> T:
        return asyncio.run(fn(*args, **kwargs))

    return run


def _client() -> Redis:
    assert REDIS_URL is not None
    return Redis.from_url(REDIS_URL, decode_responses=True)


async def _window(client: Redis) -> int:
    seconds = int((await client.time())[0])
    day_start = seconds // 86400 * 86400
    if day_start + 86400 - seconds < 15:
        await asyncio.sleep(day_start + 86400 - seconds + 1)
        seconds = int((await client.time())[0])
        day_start = seconds // 86400 * 86400
    return day_start


def _handle() -> str:
    return "hdl_" + os.urandom(32).hex()


def _idem(prefix: str) -> str:
    return f"synthetic_{prefix}_{os.urandom(6).hex()}"


async def _stage(
    client: Redis,
    handle: str,
    *,
    binding: str = BINDING,
    digest: str = DIGEST,
    idempotency_key: str,
    window_start: int,
) -> None:
    descriptor = {
        "binding": binding,
        "digest": digest,
        "idempotencyKey": idempotency_key,
        "tool": TOOL,
        "rules": [
            {"key": f"rl:session-daily:{binding}:{window_start}", "limit": 100},
            {"key": f"rl:ip-daily:{IP_BUCKET}:{window_start}", "limit": 100},
            {"key": f"rl:global-daily:{GLOBAL_BUCKET}:{window_start}", "limit": 1000},
        ],
        "windowStart": window_start,
        "windowEnd": window_start + 86400,
    }
    await client.set(f"admit:{handle}", json.dumps(descriptor), ex=60)
    index = f"admit:idx:{binding}"
    await client.sadd(index, f"admit:{handle}")
    current = await client.ttl(index)
    if current < 60:
        await client.expire(index, 60)


def _submit_body(
    handle: str,
    *,
    binding: str = BINDING,
    digest: str = DIGEST,
    idempotency_key: str,
) -> dict[str, object]:
    return {
        "schemaVersion": "1.0.0",
        "handle": handle,
        "sessionBinding": binding,
        "idempotencyKey": idempotency_key,
        "digest": digest,
        "tool": TOOL,
    }


class Api:
    def __init__(self, app: Any) -> None:
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://internal.test",
        )
        self.counter = 0

    async def __aenter__(self) -> Api:
        await self.client.__aenter__()
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.client.__aexit__(*args)

    async def request(
        self,
        method: str,
        path: str,
        payload: object | None = None,
        *,
        request_id: str | None = None,
    ) -> httpx.Response:
        self.counter += 1
        body = (
            b""
            if payload is None
            else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        )
        timestamp = str(NOW)
        nonce = f"{self.counter:022d}"
        headers = {
            "X-Request-ID": request_id or f"req_api_{self.counter:08d}",
            "X-ApplySmart-Timestamp": timestamp,
            "X-ApplySmart-Nonce": nonce,
            "X-ApplySmart-Signature": compute_signature(
                SIGNING_KEY, timestamp, nonce, method, path, body
            ),
        }
        if payload is not None:
            headers["Content-Type"] = "application/json"
        return await self.client.request(method, path, content=body, headers=headers)


def _app() -> Any:
    settings = Settings(
        APPLYSMART_APP_ENV="development",
        APPLYSMART_INTERNAL_HMAC_SECRET=SIGNING_KEY,
        APPLYSMART_RATE_LIMIT_SESSION_ACTIVE="2",
        APPLYSMART_AI_QUEUE_DEPTH_CAP="16",
        APPLYSMART_AI_JOB_LEASE_SECONDS="30s",
        APPLYSMART_RESULT_RETENTION="30m",
    )
    return settings


@async_test
async def test_real_internal_job_workflow_through_api_and_worker() -> None:
    client = _client()
    try:
        await client.flushdb()
        window_start = await _window(client)
        settings = _app()
        store = RedisJobApiStore(
            client,
            active_cap=2,
            queue_cap=16,
            retry_window=30,
            result_retention=1800,
        )
        app = create_app(
            settings,
            nonce_store=InMemoryNonceStore(now=lambda: float(NOW)),
            now=lambda: float(NOW),
            job_store=store,
        )
        handle = _handle()
        idem = _idem("api")
        await _stage(client, handle, idempotency_key=idem, window_start=window_start)
        async with Api(app) as api:
            submitted = await api.request(
                "POST",
                "/internal/v1/jobs",
                _submit_body(handle, idempotency_key=idem),
            )
            assert submitted.status_code == 202, submitted.text
            created = submitted.json()
            job_id = created["jobId"]
            assert created["state"] == "queued"
            assert await client.exists(f"admit:{handle}") == 0
            assert await client.get(keys.job_key(job_id)) is not None

            status_path = f"/internal/v1/sessions/{BINDING}/jobs/{job_id}"
            queued = await api.request("GET", status_path)
            assert queued.status_code == 200
            assert queued.json()["state"] == "queued"
            assert queued.json()["jobId"] == job_id
            assert BINDING not in queued.text and handle not in queued.text

            foreign = await api.request(
                "GET", f"/internal/v1/sessions/{OTHER_BINDING}/jobs/{job_id}"
            )
            assert foreign.status_code == 404
            assert foreign.json()["error"]["code"] == "E_NOT_FOUND"
            early_result = await api.request("GET", f"{status_path}/result")
            assert early_result.status_code == 404

            # Exact replay with a new staged handle returns the original job.
            replay_handle = _handle()
            await _stage(
                client,
                replay_handle,
                idempotency_key=idem,
                window_start=window_start,
            )
            replay = await api.request(
                "POST",
                "/internal/v1/jobs",
                _submit_body(replay_handle, idempotency_key=idem),
            )
            assert replay.status_code == 202
            assert replay.json()["jobId"] == job_id

            await client.set(keys.job_input_key(job_id), INPUT_SENTINEL, ex=1800)
            worker = JournalWorker(
                RedisWorkerStore(client),
                config=WorkerConfig(
                    lease_seconds=5,
                    deadline_seconds=10,
                    result_retention=900,
                    poll_wait_ms=0,
                ),
                clock=time.time,
            )
            cycle = await worker.process_once()
            assert cycle.processed is True
            assert cycle.terminal_state == "succeeded"
            assert cycle.acked is True
            assert await client.exists(keys.job_input_key(job_id)) == 0

            terminal = await api.request("GET", status_path)
            assert terminal.status_code == 200
            assert terminal.json()["state"] == "succeeded"
            assert terminal.json()["progress"] == 100
            result = await api.request("GET", f"{status_path}/result")
            assert result.status_code == 200
            assert result.json()["result"] == {"stub": True}
            assert result.json()["jobId"] == job_id
            assert INPUT_SENTINEL not in result.text

            # Cancel a queued job through the signed cancel route.
            cancel_handle = _handle()
            cancel_idem = _idem("cancel")
            await _stage(
                client,
                cancel_handle,
                idempotency_key=cancel_idem,
                window_start=window_start,
            )
            second = await api.request(
                "POST",
                "/internal/v1/jobs",
                _submit_body(cancel_handle, idempotency_key=cancel_idem),
            )
            assert second.status_code == 202
            second_id = second.json()["jobId"]
            cancel_body = {
                "schemaVersion": "1.0.0",
                "jobId": second_id,
                "sessionBinding": BINDING,
            }
            cancelled = await api.request(
                "POST", f"/internal/v1/jobs/{second_id}/cancel", cancel_body
            )
            assert cancelled.status_code == 200
            assert cancelled.json()["state"] == "cancelled"
            assert cancelled.json()["error"]["code"] == "E_CANCELLED"

            purge_body = {"schemaVersion": "1.0.0", "sessionBinding": BINDING}
            purged = await api.request(
                "POST", f"/internal/v1/sessions/{BINDING}/purge", purge_body
            )
            assert purged.status_code == 200
            assert purged.json()["status"] == "deleted"
            assert await client.exists(
                keys.job_key(job_id),
                keys.job_key(second_id),
                keys.session_jobs_key(BINDING),
                f"active:{BINDING}",
            ) == 0
            assert await client.keys(f"idem:{BINDING}:*") == []
    finally:
        await client.aclose()


@async_test
async def test_real_purge_partial_reports_incomplete() -> None:
    client = _client()
    try:
        await client.flushdb()
        settings = _app()
        store = RedisJobApiStore(
            client,
            active_cap=2,
            queue_cap=16,
            retry_window=30,
            result_retention=1800,
        )
        app = create_app(
            settings,
            nonce_store=InMemoryNonceStore(now=lambda: float(NOW)),
            now=lambda: float(NOW),
            job_store=store,
        )
        async with client.pipeline(transaction=False) as pipe:
            for index in range(501):
                pipe.set(f"idem:{BINDING}:{index:064x}", "{}", ex=600)
            await pipe.execute()
        async with Api(app) as api:
            response = await api.request(
                "POST",
                f"/internal/v1/sessions/{BINDING}/purge",
                {"schemaVersion": "1.0.0", "sessionBinding": BINDING},
            )
            assert response.status_code == 200
            assert response.json() == {
                "schemaVersion": "1.0.0",
                "status": "partial",
                "retryAfter": 30,
            }
            remaining = await client.keys(f"idem:{BINDING}:*")
            assert len(remaining) >= 1
            second = await api.request(
                "POST",
                f"/internal/v1/sessions/{BINDING}/purge",
                {"schemaVersion": "1.0.0", "sessionBinding": BINDING},
            )
            assert second.status_code == 200
            assert second.json()["status"] == "deleted"
            assert await client.keys(f"idem:{BINDING}:*") == []
    finally:
        await client.aclose()
