"""Inference provider contract (T-014).

Every provider accepts a :class:`ChatRequest` and returns a
:class:`ChatResponse`. Requests and responses are frozen so a provider can
never mutate the caller's request. Model output is untrusted data; schema
validation of the text remains T-016's job. The mock provider is never
evidence of model quality.
"""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

MAX_OUTPUT_TOKENS = 8192
REQUEST_ID_PATTERN = r"^[A-Za-z0-9_-]{8,64}$"

_FROZEN = ConfigDict(extra="forbid", frozen=True)


class ChatMessage(BaseModel):
    """One chat message. Content must not be empty."""

    model_config = _FROZEN

    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class ChatRequest(BaseModel):
    """One provider-agnostic inference request."""

    model_config = _FROZEN

    messages: list[ChatMessage] = Field(min_length=1)
    response_schema: dict[str, Any] | None = None
    max_output_tokens: int = Field(gt=0, le=MAX_OUTPUT_TOKENS)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    timeout_ms: int = Field(gt=0)
    request_id: str = Field(pattern=REQUEST_ID_PATTERN)


class Usage(BaseModel):
    """Token accounting; reasoning tokens only when the engine reports them."""

    model_config = _FROZEN

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class ChatResponse(BaseModel):
    """One provider-agnostic inference result."""

    model_config = _FROZEN

    text: str
    usage: Usage
    model: str
    provider: Literal["mock", "ollama"]
    finish_reason: str | None
    latency_ms: float = Field(ge=0)
    retries: int = Field(default=0, ge=0)
    # Engine timings are optional: never invent a value the engine omitted.
    load_ms: float | None = Field(default=None, ge=0)
    prompt_eval_ms: float | None = Field(default=None, ge=0)
    generation_ms: float | None = Field(default=None, ge=0)
    tokens_per_second: float | None = Field(default=None, ge=0)


class EngineStatus(BaseModel):
    """Reachability and model presence; never a configuration instruction."""

    model_config = _FROZEN

    reachable: bool
    version: str | None = None
    model_present: bool


class ModelInfo(BaseModel):
    """Typed engine metadata; no raw response body or prompt text."""

    model_config = _FROZEN

    model: str
    digest: str | None = None
    quantization: str | None = None
    parameter_size: str | None = None
    family: str | None = None
    format: str | None = None


class ChatProvider(Protocol):
    """Provider interface satisfied by the mock and Ollama adapters."""

    name: str

    async def chat(self, request: ChatRequest) -> ChatResponse: ...

    async def aclose(self) -> None: ...
