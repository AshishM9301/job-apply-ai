"""Ollama chat provider (T-014).

Uses Ollama's native ``POST /api/chat`` with ``stream: false`` and a JSON-schema
``format`` when a response schema is supplied. Prompts, messages, completions,
response bodies, URLs, and exception text are never logged or embedded in
errors. Tests inject ``httpx.MockTransport`` so no real server is contacted.
"""

import asyncio
import json
import time
from typing import Any

import httpx

from models.errors import (
    ProviderConfigurationError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from models.retry import Sleep, call_with_retries
from models.types import ChatRequest, ChatResponse, Usage


class OllamaProvider:
    """Ollama adapter; an injected client keeps tests offline."""

    name = "ollama"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        max_retries: int = 0,
        retry_backoff_ms: int = 200,
        client: httpx.AsyncClient | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._model = model
        self._max_retries = max_retries
        self._retry_backoff_ms = retry_backoff_ms
        self._sleep = sleep
        self._client = client if client is not None else httpx.AsyncClient(base_url=base_url)
        self._owns_client = client is None

    async def chat(self, request: ChatRequest) -> ChatResponse:
        started = time.perf_counter()
        payload = self._payload(request)

        async def attempt() -> httpx.Response:
            try:
                response = await self._client.post(
                    "/api/chat",
                    json=payload,
                    timeout=request.timeout_ms / 1000,
                )
            except httpx.TimeoutException:
                raise ProviderTimeoutError(self.name, request.request_id) from None
            except httpx.HTTPError:
                raise ProviderUnavailableError(self.name, request.request_id) from None
            self._raise_for_status(response, request)
            return response

        response, retries = await call_with_retries(
            attempt,
            max_retries=self._max_retries,
            backoff_ms=self._retry_backoff_ms,
            sleep=self._sleep,
        )
        latency_ms = (time.perf_counter() - started) * 1000
        body = self._parse_body(response, request)

        message = body.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise ProviderResponseError(self.name, request.request_id)
        if request.response_schema is not None:
            try:
                json.loads(content)
            except ValueError:
                raise ProviderResponseError(self.name, request.request_id) from None

        prompt_eval = body.get("prompt_eval_count")
        eval_count = body.get("eval_count")
        input_tokens = prompt_eval if isinstance(prompt_eval, int) else 0
        output_tokens = eval_count if isinstance(eval_count, int) else 0
        response_model = body.get("model")
        finish_reason = body.get("done_reason")

        return ChatResponse(
            text=content,
            usage=Usage(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=input_tokens + output_tokens,
            ),
            model=response_model if isinstance(response_model, str) else self._model,
            provider="ollama",
            finish_reason=finish_reason if isinstance(finish_reason, str) else None,
            latency_ms=latency_ms,
            retries=retries,
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _payload(self, request: ChatRequest) -> dict[str, Any]:
        return {
            "model": self._model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ],
            "stream": False,
            "format": request.response_schema if request.response_schema is not None else "json",
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_output_tokens,
            },
        }

    def _raise_for_status(self, response: httpx.Response, request: ChatRequest) -> None:
        status = response.status_code
        if status < 400:
            return
        if status >= 500:
            raise ProviderUnavailableError(self.name, request.request_id)
        if status in (401, 403, 404):
            raise ProviderConfigurationError(self.name, request.request_id)
        raise ProviderResponseError(self.name, request.request_id)

    def _parse_body(self, response: httpx.Response, request: ChatRequest) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            raise ProviderResponseError(self.name, request.request_id) from None
        if not isinstance(body, dict):
            raise ProviderResponseError(self.name, request.request_id)
        return body
