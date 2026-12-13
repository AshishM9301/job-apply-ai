"""Health endpoint behaviour."""

from fastapi.testclient import TestClient

from api.main import create_app
from config.settings import Settings


def test_health_payload(client: TestClient) -> None:
    response = client.get("/internal/v1/health")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body == {"status": "ok", "service": "ai", "version": "0.1.0"}
    assert set(body) == {"status", "service", "version"}


def test_health_version_comes_from_settings() -> None:
    app = create_app(Settings(service_version="9.9.9"))
    with TestClient(app) as client:
        response = client.get("/internal/v1/health")
    assert response.json() == {"status": "ok", "service": "ai", "version": "9.9.9"}


def test_health_exposes_no_internal_fields(client: TestClient) -> None:
    text = client.get("/internal/v1/health").text.lower()
    for marker in ("python", "hostname", "stack", "uptime", "git", "memory", "env"):
        assert marker not in text
