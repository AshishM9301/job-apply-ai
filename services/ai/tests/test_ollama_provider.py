"""Ollama provider with a fake transport: mapping, errors, retries, no leakage."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import pytest

from models.errors import (
    ProviderConfigurationError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from models.ollama import OllamaProvider
from models.types import ChatMessage, ChatRequest, ChatResponse

PROMPT_SENTINEL = "CANARY_PROMPT_VALUE_do_not_log"
RESPONSE_SENTINEL = "CANARY_RESPONSE_VALUE_do_not_log"

Handler = Callable[[httpx.Request], httpx.Response]


class RecordingSleep:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


class RecordedHandler:
    def __init__(self, handler: Handler) -> None:
        self._handler = handler
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._handler(request)


@dataclass
class Harness:
    recorded: RecordedHandler
    sleep: RecordingSleep
    provider: OllamaProvider
    client: httpx.AsyncClient

    def run(self, request: ChatRequest) -> ChatResponse:
        return asyncio.run(self.provider.chat(request))

    def close(self) -> None:
        asyncio.run(self.client.aclose())


def make_harness(handler: Handler, *, max_retries: int = 0) -> Harness:
    recorded = RecordedHandler(handler)
    sleep = RecordingSleep()
    client = httpx.AsyncClient(
        base_url="http://inference:11434",
        transport=httpx.MockTransport(recorded.handle),
    )
    provider = OllamaProvider(
        base_url="http://inference:11434",
        model="qwen3:8b",
        max_retries=max_retries,
        retry_backoff_ms=200,
        client=client,
        sleep=sleep,
    )
    return Harness(recorded=recorded, sleep=sleep, provider=provider, client=client)


def make_request(
    content: str = "hello resume", schema: dict[str, object] | None = None
) -> ChatRequest:
    return ChatRequest(
        messages=[
            ChatMessage(role="system", content="be brief"),
            ChatMessage(role="user", content=content),
        ],
        response_schema=schema,
        max_output_tokens=64,
        timeout_ms=1500,
        request_id="req_ollama_0001",
    )


def success_body(content: str = "hello there") -> dict[str, object]:
    return {
        "model": "qwen3:8b",
        "message": {"role": "assistant", "content": content},
        "done_reason": "stop",
        "prompt_eval_count": 5,
        "eval_count": 2,
    }


def test_success_maps_payload_and_response() -> None:
    harness = make_harness(
        lambda _request: httpx.Response(200, json=success_body('{"ok": true}'))
    )
    try:
        response = harness.run(make_request(schema={"type": "object"}))
    finally:
        harness.close()

    assert response.text == '{"ok": true}'
    assert response.provider == "ollama"
    assert response.model == "qwen3:8b"
    assert response.finish_reason == "stop"
    assert response.usage.input_tokens == 5
    assert response.usage.output_tokens == 2
    assert response.usage.total_tokens == 7
    assert response.usage.reasoning_tokens is None
    assert response.retries == 0

    sent = json.loads(harness.recorded.requests[0].content)
    assert sent["format"] == {"type": "object"}
    assert sent["stream"] is False
    assert sent["model"] == "qwen3:8b"
    assert sent["options"] == {"temperature": 0.0, "num_predict": 64, "num_ctx": 8192}
    assert sent["messages"][0] == {"role": "system", "content": "be brief"}


def test_string_format_without_schema() -> None:
    harness = make_harness(lambda _request: httpx.Response(200, json=success_body()))
    try:
        harness.run(make_request())
    finally:
        harness.close()
    assert json.loads(harness.recorded.requests[0].content)["format"] == "json"


def raise_timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timeout", request=request)


def raise_connect_error(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection", request=request)


@pytest.mark.parametrize(
    ("handler", "error_type"),
    [
        (raise_timeout, ProviderTimeoutError),
        (raise_connect_error, ProviderUnavailableError),
        (lambda _request: httpx.Response(500, text=RESPONSE_SENTINEL), ProviderUnavailableError),
        (lambda _request: httpx.Response(401), ProviderConfigurationError),
        (lambda _request: httpx.Response(403), ProviderConfigurationError),
        (lambda _request: httpx.Response(404), ProviderConfigurationError),
        (lambda _request: httpx.Response(418), ProviderResponseError),
        (lambda _request: httpx.Response(200, text="not json"), ProviderResponseError),
        (
            lambda _request: httpx.Response(200, json={"model": "qwen3:8b"}),
            ProviderResponseError,
        ),
    ],
)
def test_error_mapping(handler: Handler, error_type: type[Exception]) -> None:
    harness = make_harness(handler)
    try:
        with pytest.raises(error_type):
            harness.run(make_request(PROMPT_SENTINEL))
    finally:
        harness.close()


def test_malformed_model_json_with_schema_is_rejected() -> None:
    harness = make_harness(
        lambda _request: httpx.Response(200, json=success_body("not json at all"))
    )
    try:
        with pytest.raises(ProviderResponseError):
            harness.run(make_request(schema={"type": "object"}))
    finally:
        harness.close()


def test_retries_are_bounded_and_backed_off() -> None:
    harness = make_harness(lambda _request: httpx.Response(500), max_retries=2)
    try:
        with pytest.raises(ProviderUnavailableError):
            harness.run(make_request())
    finally:
        harness.close()
    assert len(harness.recorded.requests) == 3
    assert harness.sleep.delays == [0.2, 0.4]


def test_success_after_retries_records_count() -> None:
    attempts = {"count": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 3:
            return httpx.Response(500)
        return httpx.Response(200, json=success_body())

    harness = make_harness(handler, max_retries=2)
    try:
        response = harness.run(make_request())
    finally:
        harness.close()

    assert response.retries == 2
    assert len(harness.recorded.requests) == 3
    assert harness.sleep.delays == [0.2, 0.4]


def test_no_retry_without_allowance() -> None:
    harness = make_harness(lambda _request: httpx.Response(500))
    try:
        with pytest.raises(ProviderUnavailableError):
            harness.run(make_request())
    finally:
        harness.close()
    assert len(harness.recorded.requests) == 1
    assert harness.sleep.delays == []


def test_no_retry_for_client_errors() -> None:
    harness = make_harness(lambda _request: httpx.Response(401), max_retries=2)
    try:
        with pytest.raises(ProviderConfigurationError):
            harness.run(make_request())
    finally:
        harness.close()
    assert len(harness.recorded.requests) == 1


def test_no_retry_for_malformed_output() -> None:
    harness = make_harness(
        lambda _request: httpx.Response(200, json=success_body("not json")),
        max_retries=2,
    )
    try:
        with pytest.raises(ProviderResponseError):
            harness.run(make_request(schema={"type": "object"}))
    finally:
        harness.close()
    assert len(harness.recorded.requests) == 1


def test_timeout_is_retried() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("t", request=request)

    harness = make_harness(handler, max_retries=1)
    try:
        with pytest.raises(ProviderTimeoutError):
            harness.run(make_request())
    finally:
        harness.close()
    assert len(harness.recorded.requests) == 2
    assert harness.sleep.delays == [0.2]


def test_errors_never_contain_prompt_or_response(caplog: pytest.LogCaptureFixture) -> None:
    harness = make_harness(lambda _request: httpx.Response(500, text=RESPONSE_SENTINEL))
    try:
        with pytest.raises(ProviderUnavailableError) as excinfo:
            harness.run(make_request(PROMPT_SENTINEL))
    finally:
        harness.close()

    message = str(excinfo.value)
    assert PROMPT_SENTINEL not in message
    assert RESPONSE_SENTINEL not in message
    assert RESPONSE_SENTINEL not in caplog.text
    assert PROMPT_SENTINEL not in caplog.text
