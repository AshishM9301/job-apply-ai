"""Contract parity for the mock and Ollama providers (T-014)."""

import asyncio

import httpx
import pytest
from pydantic import ValidationError

from models.mock import MockProvider
from models.ollama import OllamaProvider
from models.types import ChatMessage, ChatProvider, ChatRequest, ChatResponse


def make_request(
    content: str = "hello resume", schema: dict[str, object] | None = None
) -> ChatRequest:
    return ChatRequest(
        messages=[ChatMessage(role="user", content=content)],
        response_schema=schema,
        max_output_tokens=64,
        timeout_ms=1000,
        request_id="req_contract_0001",
    )


def ollama_with_transport() -> tuple[OllamaProvider, httpx.AsyncClient]:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen3:8b",
                "message": {"role": "assistant", "content": "hello there"},
                "done_reason": "stop",
                "prompt_eval_count": 3,
                "eval_count": 2,
            },
        )

    client = httpx.AsyncClient(
        base_url="http://inference:11434", transport=httpx.MockTransport(handler)
    )
    provider = OllamaProvider(base_url="http://inference:11434", model="qwen3:8b", client=client)
    return provider, client


@pytest.mark.parametrize("kind", ["mock", "ollama"])
def test_provider_satisfies_the_contract(kind: str) -> None:
    async def scenario() -> ChatResponse:
        provider: ChatProvider
        client: httpx.AsyncClient | None = None
        if kind == "mock":
            provider = MockProvider()
        else:
            provider, client = ollama_with_transport()
        try:
            return await provider.chat(make_request())
        finally:
            await provider.aclose()
            if client is not None:
                await client.aclose()

    response = asyncio.run(scenario())
    assert response.provider == kind  # type: ignore[comparison-overlap]
    assert response.model
    assert response.usage.input_tokens >= 0
    assert response.usage.output_tokens >= 0
    assert response.latency_ms >= 0
    assert response.retries == 0


def test_request_is_immutable_and_unchanged() -> None:
    request = make_request()
    before = request.model_dump()
    asyncio.run(MockProvider().chat(request))
    assert request.model_dump() == before
    with pytest.raises(ValidationError):
        request.request_id = "changed_request_id"  # type: ignore[misc]


def test_request_validation() -> None:
    message = ChatMessage(role="user", content="hello")
    with pytest.raises(ValidationError):
        ChatRequest(messages=[], max_output_tokens=1, timeout_ms=1, request_id="req_valid_0001")
    with pytest.raises(ValidationError):
        ChatMessage(role="user", content="")
    with pytest.raises(ValidationError):
        ChatRequest(
            messages=[message], max_output_tokens=0, timeout_ms=1, request_id="req_valid_0001"
        )
    with pytest.raises(ValidationError):
        ChatRequest(messages=[message], max_output_tokens=1, timeout_ms=1, request_id="short")
    with pytest.raises(ValidationError):
        ChatRequest(
            messages=[message],
            max_output_tokens=1,
            timeout_ms=1,
            request_id="req_valid_0001",
            temperature=3.0,
        )
