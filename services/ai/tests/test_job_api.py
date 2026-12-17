"""T-024 deterministic internal job API and workflow tests."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import middleware as api_middleware
from api.main import create_app
from config.settings import Settings
from observability.metrics import reset_metrics
from schemas.jobs import JobPurgeResponse
from security.canonical import compute_signature
from security.nonce import InMemoryNonceStore
from storage.admission import MemoryAdmission
from storage.jobs import (
    JobApiUnavailableError,
    MemoryJobApiStore,
)
from storage.worker import WorkerUnavailable
from workers.worker import JournalWorker

SIGNING_KEY = "test-vector-secret-0123456789abcdef"
NOW = 1_700_000_000
DAY_START = (NOW // 86_400) * 86_400
BINDING = "a" * 64
OTHER_BINDING = "e" * 64
HANDLE = "hdl_" + "b" * 64
DIGEST = "c" * 64
TOOL = "resume_analyzer"
IDEM = "synthetic_key_api_1"
INPUT_SENTINEL = "SYNTHETIC_API_INPUT_DO_NOT_RETURN_OR_LOG"


class FakeClock:
    def __init__(self, seconds: int = DAY_START + 100) -> None:
        self.seconds = seconds

    def now(self) -> int:
        return self.seconds

    def __call__(self) -> float:
        return float(self.seconds)

    def advance(self, seconds: int) -> None:
        self.seconds += seconds


class ApiHarness:
    def __init__(
        self,
        *,
        active_cap: int = 2,
        queue_cap: int = 16,
        store_factory: Any = None,
    ) -> None:
        self.clock = FakeClock()
        self.admission = MemoryAdmission(self.clock)
        self.settings = Settings(
            APPLYSMART_APP_ENV="development",
            APPLYSMART_INTERNAL_HMAC_SECRET=SIGNING_KEY,
            APPLYSMART_RATE_LIMIT_SESSION_ACTIVE=str(active_cap),
            APPLYSMART_AI_QUEUE_DEPTH_CAP=str(queue_cap),
            APPLYSMART_AI_JOB_LEASE_SECONDS="30s",
            APPLYSMART_RESULT_RETENTION="30m",
        )
        if store_factory is None:
            self.store = MemoryJobApiStore(
                self.admission,
                active_cap=active_cap,
                queue_cap=queue_cap,
                retry_window=30,
                result_retention=1800,
            )
        else:
            self.store = store_factory(self.admission, active_cap, queue_cap)
        self.app: FastAPI = create_app(
            self.settings,
            nonce_store=InMemoryNonceStore(now=lambda: float(NOW)),
            now=lambda: float(NOW),
            job_store=self.store,
        )
        self.counter = 0

    def next_nonce(self) -> str:
        self.counter += 1
        return f"{self.counter:022d}"

    def request(
        self,
        client: TestClient,
        method: str,
        path: str,
        payload: object | None = None,
        *,
        secret: str = SIGNING_KEY,
        nonce: str | None = None,
        request_id: str | None = None,
        sign: bool = True,
    ) -> Any:
        body = (
            b""
            if payload is None
            else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        )
        headers: dict[str, str] = {"X-Request-ID": request_id or f"req_api_{self.counter:08d}"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if sign:
            chosen_nonce = nonce or self.next_nonce()
            timestamp = str(NOW)
            headers.update(
                {
                    "X-ApplySmart-Timestamp": timestamp,
                    "X-ApplySmart-Nonce": chosen_nonce,
                    "X-ApplySmart-Signature": compute_signature(
                        secret, timestamp, chosen_nonce, method, path, body
                    ),
                }
            )
        return client.request(method, path, content=body, headers=headers)

    def stage(
        self,
        handle: str = HANDLE,
        *,
        binding: str = BINDING,
        digest: str = DIGEST,
        idempotency_key: str = IDEM,
        tool: str = TOOL,
        ttl: int = 60,
    ) -> None:
        descriptor = {
            "binding": binding,
            "digest": digest,
            "idempotencyKey": idempotency_key,
            "tool": tool,
            "rules": [
                {"key": f"rl:session-daily:{binding}:{DAY_START}", "limit": 100},
                {"key": f"rl:ip-daily:{'d' * 64}:{DAY_START}", "limit": 100},
                {"key": f"rl:global-daily:{'0' * 64}:{DAY_START}", "limit": 1000},
            ],
            "windowStart": DAY_START,
            "windowEnd": DAY_START + 86_400,
        }
        asyncio.run(self.admission.stage_descriptor(handle, descriptor, ttl))

    def submit_body(
        self,
        *,
        handle: str = HANDLE,
        binding: str = BINDING,
        digest: str = DIGEST,
        idempotency_key: str = IDEM,
        tool: str = TOOL,
    ) -> dict[str, object]:
        return {
            "schemaVersion": "1.0.0",
            "handle": handle,
            "sessionBinding": binding,
            "idempotencyKey": idempotency_key,
            "digest": digest,
            "tool": tool,
        }

    def worker(self) -> JournalWorker:
        return JournalWorker.from_settings(
            self.admission,
            self.settings,
            clock=self.clock,
            poll_wait_ms=0,
        )


def test_submit_status_result_workflow_and_ownership() -> None:
    harness = ApiHarness()
    harness.stage()
    with TestClient(harness.app, raise_server_exceptions=False) as client:
        response = harness.request(
            client, "POST", "/internal/v1/jobs", harness.submit_body()
        )
        assert response.status_code == 202
        created = response.json()
        assert created["schemaVersion"] == "1.0.0"
        assert created["state"] == "queued"
        job_id = created["jobId"]
        assert job_id.startswith("job_")
        assert created["createdAt"].endswith("Z")
        assert BINDING not in response.text and HANDLE not in response.text

        status_path = f"/internal/v1/sessions/{BINDING}/jobs/{job_id}"
        status = harness.request(client, "GET", status_path)
        assert status.status_code == 200
        body = status.json()
        assert body["jobId"] == job_id
        assert body["state"] == "queued"
        assert body["tool"] == TOOL
        assert body["progress"] == 0
        assert "sessionBinding" not in body

        foreign_path = f"/internal/v1/sessions/{OTHER_BINDING}/jobs/{job_id}"
        foreign = harness.request(client, "GET", foreign_path)
        missing_path = f"/internal/v1/sessions/{BINDING}/jobs/job_{'0' * 20}"
        missing = harness.request(client, "GET", missing_path)
        assert foreign.status_code == 404 and missing.status_code == 404
        assert foreign.json()["error"]["code"] == "E_NOT_FOUND"
        assert missing.json()["error"]["code"] == "E_NOT_FOUND"
        assert foreign.json()["error"]["message"] == missing.json()["error"]["message"]

        mismatch = harness.request(
            client,
            "GET",
            status_path,
            {"schemaVersion": "1.0.0", "jobId": job_id, "sessionBinding": OTHER_BINDING},
        )
        assert mismatch.status_code == 400
        assert mismatch.json()["error"]["code"] == "E_INPUT_INVALID"

        early_result = harness.request(
            client, "GET", f"{status_path}/result"
        )
        assert early_result.status_code == 404

        harness.admission.seed_input_for_test(job_id, INPUT_SENTINEL)
        cycle = asyncio.run(harness.worker().process_once())
        assert cycle.processed is True and cycle.terminal_state == "succeeded"

        terminal = harness.request(client, "GET", status_path)
        assert terminal.status_code == 200
        assert terminal.json()["state"] == "succeeded"
        assert terminal.json()["progress"] == 100
        assert harness.admission.input_for_test(job_id) is None

        result = harness.request(client, "GET", f"{status_path}/result")
        assert result.status_code == 200
        result_body = result.json()
        assert result_body["schemaVersion"] == "1.0.0"
        assert result_body["jobId"] == job_id
        assert result_body["tool"] == TOOL
        assert result_body["result"] == {"stub": True}
        assert INPUT_SENTINEL not in result.text and BINDING not in result.text

        # A signed lookup body is accepted when it matches the path.
        with_body = harness.request(
            client,
            "GET",
            f"{status_path}/result",
            {"schemaVersion": "1.0.0", "jobId": job_id, "sessionBinding": BINDING},
        )
        assert with_body.status_code == 200 and with_body.json() == result_body

        foreign_result = harness.request(
            client, "GET", f"/internal/v1/sessions/{OTHER_BINDING}/jobs/{job_id}/result"
        )
        assert foreign_result.status_code == 404
        assert foreign_result.json()["error"]["code"] == "E_NOT_FOUND"


def test_replay_conflict_rate_limit_and_validation_are_safe() -> None:
    harness = ApiHarness(active_cap=1, queue_cap=16)
    harness.stage(handle="hdl_" + "1" * 64)
    with TestClient(harness.app, raise_server_exceptions=False) as client:
        first = harness.request(
            client,
            "POST",
            "/internal/v1/jobs",
            harness.submit_body(handle="hdl_" + "1" * 64),
        )
        assert first.status_code == 202
        job_id = first.json()["jobId"]
        assert asyncio.run(harness.admission.state())["counters"] == 3

        # Exact replay with a new staged handle returns the original job and no new charge.
        harness.stage(handle="hdl_" + "2" * 64)
        replay = harness.request(
            client,
            "POST",
            "/internal/v1/jobs",
            harness.submit_body(handle="hdl_" + "2" * 64),
        )
        assert replay.status_code == 202
        assert replay.json()["jobId"] == job_id
        assert asyncio.run(harness.admission.state())["counters"] == 3

        # Same key with changed digest is rejected, leaving the descriptor intact.
        harness.stage(
            handle="hdl_" + "3" * 64,
            digest="e" * 64,
        )
        conflict = harness.request(
            client,
            "POST",
            "/internal/v1/jobs",
            harness.submit_body(handle="hdl_" + "3" * 64, digest="e" * 64),
        )
        assert conflict.status_code == 400
        assert conflict.json()["error"]["code"] == "E_INPUT_INVALID"
        assert f"admit:hdl_{'3' * 64}" in harness.admission._descriptors
        assert asyncio.run(harness.admission.state())["counters"] == 3

        # Active capacity rejection returns a bounded Retry-After and no partial state.
        harness.stage(
            handle="hdl_" + "4" * 64,
            idempotency_key="synthetic_key_api_2",
        )
        limited = harness.request(
            client,
            "POST",
            "/internal/v1/jobs",
            harness.submit_body(
                handle="hdl_" + "4" * 64,
                idempotency_key="synthetic_key_api_2",
            ),
        )
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "E_RATE_LIMITED"
        retry_after = limited.headers.get("retry-after")
        assert retry_after is not None and 1 <= int(retry_after) <= 60
        assert asyncio.run(harness.admission.state())["counters"] == 3
        assert asyncio.run(harness.admission.state())["active"] == 1

        missing = harness.request(
            client,
            "POST",
            "/internal/v1/jobs",
            harness.submit_body(
                handle="hdl_" + "9" * 64,
                idempotency_key="synthetic_key_api_3",
            ),
        )
        assert missing.status_code == 400

        # Strict body validation lists fields only and never echoes values.
        invalid = harness.request(
            client,
            "POST",
            "/internal/v1/jobs",
            {
                **harness.submit_body(),
                "tool": "SENTINEL_TOOL_VALUE",
                "extra": "SENTINEL_EXTRA_VALUE",
            },
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "E_VALIDATION"
        assert "SENTINEL" not in invalid.text
        fields = invalid.json()["error"]["fields"]
        assert "body.tool" in fields and "body.extra" in fields


def test_cancel_purge_and_partial_purge_route() -> None:
    harness = ApiHarness()
    harness.stage(handle="hdl_" + "1" * 64)
    with TestClient(harness.app, raise_server_exceptions=False) as client:
        submitted = harness.request(
            client,
            "POST",
            "/internal/v1/jobs",
            harness.submit_body(handle="hdl_" + "1" * 64),
        )
        job_id = submitted.json()["jobId"]
        cancel_path = f"/internal/v1/jobs/{job_id}/cancel"
        cancel_body = {
            "schemaVersion": "1.0.0",
            "jobId": job_id,
            "sessionBinding": BINDING,
        }
        mismatch = harness.request(
            client,
            "POST",
            cancel_path,
            {**cancel_body, "jobId": f"job_{'0' * 20}"},
        )
        assert mismatch.status_code == 400
        foreign = harness.request(
            client,
            "POST",
            cancel_path,
            {**cancel_body, "sessionBinding": OTHER_BINDING},
        )
        assert foreign.status_code == 404
        cancelled = harness.request(client, "POST", cancel_path, cancel_body)
        assert cancelled.status_code == 200
        assert cancelled.json()["state"] == "cancelled"
        assert cancelled.json()["error"]["code"] == "E_CANCELLED"
        again = harness.request(client, "POST", cancel_path, cancel_body)
        assert again.status_code == 200 and again.json()["state"] == "cancelled"
        missing = harness.request(
            client,
            "POST",
            f"/internal/v1/jobs/job_{'0' * 20}/cancel",
            {**cancel_body, "jobId": f"job_{'0' * 20}"},
        )
        assert missing.status_code == 404

        # Running cancellation flags the job and returns its running status.
        harness.stage(handle="hdl_" + "2" * 64, idempotency_key="synthetic_key_api_2")
        running = harness.request(
            client,
            "POST",
            "/internal/v1/jobs",
            harness.submit_body(
                handle="hdl_" + "2" * 64, idempotency_key="synthetic_key_api_2"
            ),
        )
        running_id = running.json()["jobId"]
        asyncio.run(harness.admission.ensure_group())
        delivery = asyncio.run(harness.admission.read_new("test"))
        assert delivery is not None
        asyncio.run(
            harness.admission.claim(
                running_id,
                claim_token="a" * 32,
                lease_seconds=30,
                delivery_count=1,
                reclaimed=False,
                result_retention=900,
            )
        )
        running_cancel = harness.request(
            client,
            "POST",
            f"/internal/v1/jobs/{running_id}/cancel",
            {
                "schemaVersion": "1.0.0",
                "jobId": running_id,
                "sessionBinding": BINDING,
            },
        )
        assert running_cancel.status_code == 200
        assert running_cancel.json()["state"] == "running"
        assert running_cancel.json()["phase"] == "cancelling"

        purge_path = f"/internal/v1/sessions/{BINDING}/purge"
        purge_body = {"schemaVersion": "1.0.0", "sessionBinding": BINDING}
        bad_purge = harness.request(
            client,
            "POST",
            purge_path,
            {"schemaVersion": "1.0.0", "sessionBinding": OTHER_BINDING},
        )
        assert bad_purge.status_code == 400
        purged = harness.request(client, "POST", purge_path, purge_body)
        assert purged.status_code == 200
        assert purged.json() == {"schemaVersion": "1.0.0", "status": "deleted"}
        assert asyncio.run(harness.admission.state())["jobs"] == 0
        assert asyncio.run(harness.admission.state())["active"] == 0
        assert asyncio.run(harness.admission.state())["queue"] == 0
        assert BINDING not in harness.admission._indexes
        second = harness.request(client, "POST", purge_path)
        assert second.status_code == 200 and second.json()["status"] == "deleted"

    class PartialStore(MemoryJobApiStore):
        async def purge(self, binding: str) -> JobPurgeResponse:
            return JobPurgeResponse(status="partial", retry_after=30)

    partial = ApiHarness(
        store_factory=lambda admission, active, queue: PartialStore(
            admission,
            active_cap=active,
            queue_cap=queue,
            retry_window=30,
            result_retention=1800,
        )
    )
    with TestClient(partial.app, raise_server_exceptions=False) as client:
        response = partial.request(
            client,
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


def test_metrics_auth_observability_and_redaction(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    reset_metrics()
    events: list[dict[str, Any]] = []

    def capture(level: str, event: str, fields: dict[str, Any] | None = None) -> None:
        events.append({"level": level, "event": event, "fields": fields or {}})

    monkeypatch.setattr(api_middleware, "log_event", capture)
    harness = ApiHarness()
    harness.stage()
    with TestClient(harness.app, raise_server_exceptions=False) as client:
        assert harness.request(
            client, "GET", "/internal/v1/metrics", sign=False
        ).status_code == 401
        harness.app.add_api_route(
            "/boom",
            lambda: (_ for _ in ()).throw(RuntimeError("CANARY_API_DETAIL")),
        )
        boom = harness.request(client, "GET", "/boom", sign=False)
        assert boom.status_code == 500
        assert "CANARY_API_DETAIL" not in boom.text
        events_after_boom = [event for event in events if event["event"] == "http.request"]
        assert events_after_boom[-1]["fields"]["status"] == "5xx"
        assert events_after_boom[-1]["fields"]["errorCode"] == "E_INTERNAL"

        # Method and validation/error mappings are correct in http.request events.
        with caplog.at_level(logging.DEBUG):
            method_error = harness.request(client, "POST", "/internal/v1/health")
            assert method_error.status_code == 405
            event_405 = [
                event for event in events if event["event"] == "http.request"
            ][-1]
            assert event_405["fields"]["status"] == "4xx"
            assert event_405["fields"]["errorCode"] == "E_METHOD_NOT_ALLOWED"
            validation_error = harness.request(
                client,
                "POST",
                "/internal/v1/jobs",
                {"handle": "bad", "extra": "SENTINEL_EXTRA_VALUE"},
            )
            assert validation_error.status_code == 422
            event_422 = [
                event for event in events if event["event"] == "http.request"
            ][-1]
            assert event_422["fields"]["errorCode"] == "E_VALIDATION"

            submitted = harness.request(
                client, "POST", "/internal/v1/jobs", harness.submit_body()
            )
            assert submitted.status_code == 202
            metrics = harness.request(client, "GET", "/internal/v1/metrics")
            assert metrics.status_code == 200
            assert metrics.headers["cache-control"] == "no-store"
            snapshot_data = metrics.json()
            assert "http_requests_total" in snapshot_data
            assert HANDLE not in metrics.text and DIGEST not in metrics.text
            assert BINDING not in metrics.text

        # Replayed nonce is rejected after the first valid request.
        nonce = "A" * 22
        first = harness.request(
            client,
            "GET",
            "/internal/v1/metrics",
            nonce=nonce,
            request_id="req_replay_test",
        )
        second = harness.request(
            client,
            "GET",
            "/internal/v1/metrics",
            nonce=nonce,
            request_id="req_replay_test",
        )
        assert first.status_code == 200 and second.status_code == 401

        combined_logs = json.dumps(events) + caplog.text
        for forbidden in (
            HANDLE,
            DIGEST,
            BINDING,
            INPUT_SENTINEL,
            "CANARY_API_DETAIL",
            "SENTINEL_EXTRA_VALUE",
        ):
            assert forbidden not in combined_logs
        assert HANDLE not in submitted.text and DIGEST not in submitted.text


def test_storage_outage_maps_to_safe_503() -> None:
    class OutageStore(MemoryJobApiStore):
        async def submit(self, request: Any) -> Any:
            raise JobApiUnavailableError()

        async def status(self, binding: str, job_id: str) -> Any:
            raise WorkerUnavailable()

    harness = ApiHarness(
        store_factory=lambda admission, active, queue: OutageStore(
            admission,
            active_cap=active,
            queue_cap=queue,
            retry_window=30,
            result_retention=1800,
        )
    )
    harness.stage()
    with TestClient(harness.app, raise_server_exceptions=False) as client:
        response = harness.request(
            client, "POST", "/internal/v1/jobs", harness.submit_body()
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "E_UNAVAILABLE"
        assert "Worker storage" not in response.text
