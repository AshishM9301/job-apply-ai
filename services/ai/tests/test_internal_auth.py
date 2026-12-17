"""Internal HMAC authentication tests (T-009)."""

import logging
from collections.abc import Callable

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from api.main import create_app
from config.settings import Settings
from security.auth import MAX_BODY_BYTES
from security.canonical import compute_signature, hash_body
from security.nonce import InMemoryNonceStore, NonceStore, NonceStoreUnavailable

SECRET = "test-vector-secret-0123456789abcdef"
NOW = 1_700_000_000
NONCE = "ABCDEFGHIJKLMNOPQRSTUV"
BODY = b'{"tool":"resume_analyzer"}'
BODY_SHA = "2d384245ef8d14ed909f1274ce20e2405366b7b3b1161f813e075dc22fee128a"
SIGNATURE = "7fad30b886d31e709a00267750dae1cc3119d2216642e72a5ca2df687e3a21e0"
PROBE = "/internal/v1/probe"
REDIS_SENTINEL = "redis://SENTINEL-DO-NOT-LOG:6379/0"


def signed_headers(
    method: str = "GET",
    path: str = PROBE,
    body: bytes = b"",
    timestamp: int = NOW,
    nonce: str = NONCE,
    secret: str = SECRET,
    request_id: str = "req_vector1234",
) -> dict[str, str]:
    signature = compute_signature(secret, str(timestamp), nonce, method, path, body)
    return {
        "X-ApplySmart-Timestamp": str(timestamp),
        "X-ApplySmart-Nonce": nonce,
        "X-ApplySmart-Signature": signature,
        "X-Request-ID": request_id,
    }


def make_app(
    *,
    nonce_store: NonceStore | None = None,
    now: Callable[[], float] | None = None,
    secret: str | None = SECRET,
) -> tuple[FastAPI, list[str]]:
    settings = Settings(
        APPLYSMART_APP_ENV="development",
        APPLYSMART_INTERNAL_HMAC_SECRET=secret,
    )
    clock = now or (lambda: float(NOW))
    app = create_app(
        settings,
        nonce_store=nonce_store or InMemoryNonceStore(now=clock),
        now=clock,
    )
    calls: list[str] = []

    @app.get(PROBE)
    @app.post(PROBE)
    async def probe(request: Request) -> JSONResponse:
        calls.append(str(request.state.request_id))
        return JSONResponse({"status": "ok", "request_id": request.state.request_id})

    return app, calls


def client_for(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def test_cross_language_signature_vector() -> None:
    assert hash_body(BODY) == BODY_SHA
    assert (
        compute_signature(SECRET, str(NOW), NONCE, "POST", "/internal/v1/jobs", BODY)
        == SIGNATURE
    )


def test_signed_request_reaches_route_and_echoes_request_id() -> None:
    app, calls = make_app()
    with client_for(app) as client:
        response = client.get(PROBE, headers=signed_headers())
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["x-request-id"] == "req_vector1234"
    assert calls == ["req_vector1234"]


def test_missing_request_id_is_generated() -> None:
    app, _ = make_app()
    headers = signed_headers()
    headers.pop("X-Request-ID")
    with client_for(app) as client:
        response = client.get(PROBE, headers=headers)
    assert response.status_code == 200
    assert response.headers["x-request-id"].startswith("req_")


def test_health_and_ready_are_exempt() -> None:
    app, _ = make_app()
    with client_for(app) as client:
        assert client.get("/internal/v1/health").status_code == 200
        assert client.get("/ready").status_code == 200


def test_exact_internal_root_is_protected() -> None:
    app, _ = make_app()
    reached: list[str] = []

    @app.get("/internal/v1")
    async def internal_root() -> JSONResponse:
        reached.append("root")
        return JSONResponse({"status": "ok"})

    with client_for(app) as client:
        assert client.get("/internal/v1").status_code == 401
        signed = client.get(
            "/internal/v1", headers=signed_headers(path="/internal/v1")
        )
        assert signed.status_code == 200
        assert reached == ["root"]


@pytest.mark.parametrize(
    "name",
    [
        "X-ApplySmart-Timestamp",
        "X-ApplySmart-Nonce",
        "X-ApplySmart-Signature",
    ],
)
def test_missing_header_is_rejected(name: str) -> None:
    app, calls = make_app()
    headers = signed_headers()
    headers.pop(name)
    with client_for(app) as client:
        response = client.get(PROBE, headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "E_UNAUTHORIZED"
    assert calls == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"timestamp": 0},
        {"timestamp": NOW + 31},
        {"timestamp": NOW - 31},
    ],
)
def test_bad_timestamp_is_rejected(overrides: dict[str, int]) -> None:
    app, _ = make_app()
    with client_for(app) as client:
        response = client.get(PROBE, headers=signed_headers(**overrides))
    assert response.status_code == 401


@pytest.mark.parametrize("offset", [-29, 29])
def test_skew_within_window_is_accepted(offset: int) -> None:
    app, _ = make_app()
    with client_for(app) as client:
        response = client.get(
            PROBE,
            headers=signed_headers(
                timestamp=NOW + offset, nonce=f"{offset:04d}ABCDEFGHIJKLMNOPQR"
            ),
        )
    assert response.status_code == 200


def test_malformed_timestamp_nonce_and_signature_are_rejected() -> None:
    app, _ = make_app()
    with client_for(app) as client:
        assert (
            client.get(
                PROBE,
                headers=signed_headers(timestamp=NOW, nonce="AAAAAAAAAAAAAAAAAAAAAA")
                | {"X-ApplySmart-Timestamp": "01700000000"},
            ).status_code
            == 401
        )
        assert (
            client.get(
                PROBE,
                headers=signed_headers(nonce="not-valid!") | {"X-ApplySmart-Nonce": "bad!"},
            ).status_code
            == 401
        )
        assert (
            client.get(
                PROBE,
                headers=signed_headers()
                | {"X-ApplySmart-Signature": "abc"},
            ).status_code
            == 401
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"body": b"tampered"},
        {"path": "/internal/v1/other"},
        {"method": "POST"},
    ],
)
def test_tampered_request_is_rejected(kwargs: dict[str, object]) -> None:
    app, calls = make_app()
    with client_for(app) as client:
        response = client.get(PROBE, headers=signed_headers(**kwargs))
    assert response.status_code == 401
    assert calls == []


def test_replayed_nonce_is_rejected() -> None:
    app, _ = make_app()
    headers = signed_headers()
    with client_for(app) as client:
        assert client.get(PROBE, headers=headers).status_code == 200
        second = client.get(PROBE, headers=headers)
    assert second.status_code == 401
    assert second.json()["error"]["code"] == "E_UNAUTHORIZED"


def test_rejected_signature_does_not_consume_nonce() -> None:
    app, _ = make_app()
    bad = signed_headers()
    bad["X-ApplySmart-Signature"] = "0" * 64
    with client_for(app) as client:
        assert client.get(PROBE, headers=bad).status_code == 401
        assert client.get(PROBE, headers=signed_headers()).status_code == 200


def test_query_string_is_not_covered() -> None:
    app, calls = make_app()
    with client_for(app) as client:
        response = client.get(f"{PROBE}?x=1", headers=signed_headers())
    assert response.status_code == 401
    assert calls == []


def test_oversized_body_is_rejected() -> None:
    app, calls = make_app()
    body = b"x" * (MAX_BODY_BYTES + 1)
    with client_for(app) as client:
        response = client.post(PROBE, content=body, headers=signed_headers("POST", PROBE, body))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "E_INPUT_TOO_LARGE"
    assert calls == []


class BrokenStore:
    async def claim(self, nonce: str) -> bool:
        raise NonceStoreUnavailable(REDIS_SENTINEL)


def test_nonce_store_outage_is_retryable_and_sanitized(caplog: pytest.LogCaptureFixture) -> None:
    app, calls = make_app(nonce_store=BrokenStore())
    with caplog.at_level(logging.WARNING), client_for(app) as client:
        response = client.get(PROBE, headers=signed_headers())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "E_UNAVAILABLE"
    assert calls == []
    assert REDIS_SENTINEL not in response.text
    assert REDIS_SENTINEL not in caplog.text


def test_auth_failure_carries_request_id_and_leaks_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app, _ = make_app()
    headers = signed_headers()
    with caplog.at_level(logging.WARNING), client_for(app) as client:
        response = client.get(PROBE, headers=headers | {"X-ApplySmart-Signature": "0" * 64})
    assert response.status_code == 401
    assert response.headers["x-request-id"] == "req_vector1234"
    combined = response.text + caplog.text
    for sentinel in (SECRET, headers["X-ApplySmart-Signature"], NONCE, "resume_analyzer"):
        assert sentinel not in combined
