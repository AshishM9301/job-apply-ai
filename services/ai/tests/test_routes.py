"""Route inventory and request-ID rules."""

import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

REQUEST_ID_PATTERN = re.compile(r"^req_[0-9a-f]{32}$")


def test_route_inventory_is_minimal(app: FastAPI) -> None:
    # FastAPI 0.168 keeps included routers lazy in app.routes, so the
    # generated OpenAPI paths are the stable inventory.
    paths = app.openapi()["paths"]
    assert set(paths) == {"/internal/v1/health", "/ready"}
    for path_item in paths.values():
        assert set(path_item) == {"get"}


def test_docs_and_openapi_are_disabled(client: TestClient) -> None:
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == 404


def test_request_id_is_generated(client: TestClient) -> None:
    response = client.get("/internal/v1/health")
    header = response.headers["x-request-id"]
    assert REQUEST_ID_PATTERN.fullmatch(header)


def test_valid_client_request_id_is_accepted(client: TestClient) -> None:
    response = client.get("/internal/v1/health", headers={"X-Request-ID": "client_req-1234"})
    assert response.headers["x-request-id"] == "client_req-1234"


def test_invalid_client_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/internal/v1/health", headers={"X-Request-ID": "bad id!"})
    header = response.headers["x-request-id"]
    assert header != "bad id!"
    assert REQUEST_ID_PATTERN.fullmatch(header)
