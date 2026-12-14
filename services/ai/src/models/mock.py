"""Deterministic mock provider (T-014).

The mock is for CI, unit tests, and UI development only. It is **never**
evidence of model quality or accuracy.

Responses are keyed by the first line of the last user message and loaded from
``fixtures/mock_fixtures.json`` at construction time (no filesystem access at
call time). Reserved keys inject failures: ``__mock_timeout__``,
``__mock_unavailable__``, ``__mock_malformed__``. Usage is derived from
whitespace token counts, so identical requests produce identical responses.
"""

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from models.errors import (
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from models.types import ChatRequest, ChatResponse, Usage

FIXTURES_PATH = Path(__file__).parent / "fixtures" / "mock_fixtures.json"
DEFAULT_MODEL = "mock-model"


class MockFixture(BaseModel):
    """One fixture entry; ``error`` injects a typed failure."""

    model_config = ConfigDict(extra="forbid")

    text: str | None = None
    model: str = DEFAULT_MODEL
    finish_reason: str | None = "stop"
    error: Literal["timeout", "unavailable", "malformed"] | None = None


def fixture_key(request: ChatRequest) -> str:
    """Stable key: first line of the last user message."""
    for message in reversed(request.messages):
        if message.role == "user":
            return message.content.splitlines()[0].strip()
    return request.messages[-1].content.splitlines()[0].strip()


def count_tokens(text: str) -> int:
    """Deterministic whitespace token count."""
    return len(text.split())


class MockProvider:
    """Network-free provider satisfying the same contract as Ollama."""

    name = "mock"

    def __init__(self, fixtures: dict[str, dict[str, Any]] | None = None) -> None:
        raw = (
            fixtures
            if fixtures is not None
            else json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
        )
        self._fixtures = {key: MockFixture.model_validate(value) for key, value in raw.items()}

    async def chat(self, request: ChatRequest) -> ChatResponse:
        fixture = self._fixtures.get(fixture_key(request), MockFixture())
        if fixture.error == "timeout":
            raise ProviderTimeoutError(self.name, request.request_id)
        if fixture.error == "unavailable":
            raise ProviderUnavailableError(self.name, request.request_id)
        if fixture.error == "malformed":
            raise ProviderResponseError(self.name, request.request_id)

        text = fixture.text
        if text is None:
            text = "{}" if request.response_schema is not None else "mock response"
        if request.response_schema is not None:
            try:
                json.loads(text)
            except ValueError:
                raise ProviderResponseError(self.name, request.request_id) from None

        input_tokens = sum(count_tokens(message.content) for message in request.messages)
        output_tokens = count_tokens(text)
        return ChatResponse(
            text=text,
            usage=Usage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
            ),
            model=fixture.model,
            provider="mock",
            finish_reason=fixture.finish_reason,
            latency_ms=0.0,
            retries=0,
        )

    async def aclose(self) -> None:
        return None
