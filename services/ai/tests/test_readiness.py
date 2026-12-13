"""Readiness registry behaviour."""

from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_empty_registry_is_ready(client: TestClient) -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_failing_check_returns_503_without_details(app: FastAPI, client: TestClient) -> None:
    app.state.readiness.register("redis", lambda: False)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert "redis" not in response.text


def test_passing_check_is_ready(app: FastAPI, client: TestClient) -> None:
    app.state.readiness.register("database", lambda: True)
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_check_exception_is_not_exposed(app: FastAPI, client: TestClient) -> None:
    def boom() -> bool:
        raise RuntimeError("CANARY_READINESS_DETAIL")

    app.state.readiness.register("boom", boom)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert "CANARY_READINESS_DETAIL" not in response.text
