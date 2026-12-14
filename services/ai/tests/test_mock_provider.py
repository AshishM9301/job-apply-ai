"""Deterministic mock provider behaviour (T-014)."""

import asyncio
import json
import socket

import pytest

from models.errors import (
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from models.mock import MockProvider
from models.types import ChatMessage, ChatRequest


def make_request(content: str, schema: dict[str, object] | None = None) -> ChatRequest:
    return ChatRequest(
        messages=[ChatMessage(role="user", content=content)],
        response_schema=schema,
        max_output_tokens=64,
        timeout_ms=1000,
        request_id="req_mock_0001",
    )


def test_identical_requests_produce_identical_responses() -> None:
    provider = MockProvider()
    first = asyncio.run(provider.chat(make_request("hello resume")))
    second = asyncio.run(provider.chat(make_request("hello resume")))
    assert first == second


def test_different_fixture_key_produces_different_output() -> None:
    provider = MockProvider()
    first = asyncio.run(provider.chat(make_request("hello resume")))
    second = asyncio.run(provider.chat(make_request("hello job description")))
    assert first.text != second.text


@pytest.mark.parametrize(
    ("content", "error_type"),
    [
        ("__mock_timeout__", ProviderTimeoutError),
        ("__mock_unavailable__", ProviderUnavailableError),
        ("__mock_malformed__", ProviderResponseError),
    ],
)
def test_failure_injection(content: str, error_type: type[Exception]) -> None:
    with pytest.raises(error_type):
        asyncio.run(MockProvider().chat(make_request(content)))


def test_schema_request_returns_valid_json() -> None:
    response = asyncio.run(
        MockProvider().chat(make_request("structured request", {"type": "object"}))
    )
    assert isinstance(json.loads(response.text), dict)


def test_schema_request_rejects_non_json_fixture() -> None:
    with pytest.raises(ProviderResponseError):
        asyncio.run(MockProvider().chat(make_request("hello resume", {"type": "object"})))


def test_mock_makes_no_network_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbid(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    # Create the event loop first: on Windows the loop itself creates a socket
    # pair, which is not a network call by the provider.
    loop = asyncio.new_event_loop()
    try:
        monkeypatch.setattr(socket, "socket", forbid)
        loop.run_until_complete(MockProvider().chat(make_request("hello resume")))
    finally:
        loop.close()
