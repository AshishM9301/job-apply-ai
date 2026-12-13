"""Error shape and sanitization."""

from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_unhandled_exception_returns_generic_500(app: FastAPI) -> None:
    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("CANARY_INTERNAL_DETAIL")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "E_INTERNAL"
    assert body["error"]["message"] == "An internal error occurred."
    assert body["error"]["requestId"].startswith("req_")
    assert response.headers["x-request-id"] == body["error"]["requestId"]
    assert "CANARY_INTERNAL_DETAIL" not in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text


def test_unknown_route_returns_error_shape(client: TestClient) -> None:
    response = client.get("/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "E_NOT_FOUND"
    assert body["error"]["requestId"].startswith("req_")


def test_validation_error_lists_fields_without_values(app: FastAPI) -> None:
    @app.get("/echo")
    def echo(limit: int) -> dict[str, int]:
        return {"limit": limit}

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/echo", params={"limit": "CANARY_NOT_A_NUMBER"})

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "E_VALIDATION"
    assert body["error"]["fields"] == ["query.limit"]
    assert "CANARY_NOT_A_NUMBER" not in response.text
