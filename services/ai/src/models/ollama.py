"""Ollama chat provider (T-014, extended by T-014A).

Uses Ollama's native ``POST /api/chat`` with ``stream: false`` and a JSON-schema
``format`` when a response schema is supplied. Prompts, messages, completions,
response bodies, URLs, and exception text are never logged or embedded in
errors. Tests inject ``httpx.MockTransport`` so no real server is contacted.

T-014A adds health, typed model metadata, engine timings, and explicit unload.
No method here pulls, installs, or deletes a model.
"""

import asyncio
import json
import math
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
from models.types import ChatRequest, ChatResponse, EngineStatus, ModelInfo, Usage

_REQUEST_ID = "startup"
DEFAULT_CONTEXT_TOKENS = 8192
DEFAULT_MAX_OUTPUT_TOKENS = 2048
DEFAULT_HEALTH_TIMEOUT_SECONDS = 5
_NANOSECONDS_PER_SECOND = 1_000_000_000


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
        context_tokens: int | None = None,
        max_output_tokens: int | None = None,
        health_timeout_seconds: int | None = None,
        client: httpx.AsyncClient | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._model = model
        self._max_retries = max_retries
        self._retry_backoff_ms = retry_backoff_ms
        self._context_tokens = context_tokens or DEFAULT_CONTEXT_TOKENS
        self._max_output_tokens = max_output_tokens or DEFAULT_MAX_OUTPUT_TOKENS
        self._health_timeout_seconds = health_timeout_seconds or DEFAULT_HEALTH_TIMEOUT_SECONDS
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
            load_ms=self._duration_ms(body.get("load_duration")),
            prompt_eval_ms=self._duration_ms(body.get("prompt_eval_duration")),
            generation_ms=self._duration_ms(body.get("eval_duration")),
            tokens_per_second=self._tokens_per_second(body),
        )

    async def health(self) -> EngineStatus:
        """Report reachability, engine version, and configured model presence.

        An unreachable, slow, or malformed engine yields a status, never an
        exception. A missing model is reported, never installed or pulled.
        """
        try:
            version_response = await self._client.get(
                "/api/version", timeout=self._health_timeout_seconds
            )
            tags_response = await self._client.get(
                "/api/tags", timeout=self._health_timeout_seconds
            )
        except (httpx.HTTPError, ValueError):
            return EngineStatus(reachable=False, model_present=False)
        if version_response.status_code >= 400 or tags_response.status_code >= 400:
            return EngineStatus(reachable=False, model_present=False)
        try:
            version_body = version_response.json()
            tags_body = tags_response.json()
        except ValueError:
            return EngineStatus(reachable=False, model_present=False)
        version = None
        if isinstance(version_body, dict):
            candidate = version_body.get("version")
            if isinstance(candidate, str) and candidate:
                version = candidate
        present = self._model_present(tags_body)
        return EngineStatus(reachable=True, version=version, model_present=present)

    async def describe_model(self) -> ModelInfo:
        """Return typed metadata from `/api/tags` and `/api/show`.

        Malformed bodies raise the existing sanitized provider error; no raw
        body, prompt, or URL is included.
        """
        tags_body = self._parse_body_without_request(await self._get("/api/tags"))
        digest = None
        models = tags_body.get("models")
        if isinstance(models, list):
            for entry in models:
                if isinstance(entry, dict) and entry.get("name") == self._model:
                    candidate = entry.get("digest")
                    if isinstance(candidate, str) and candidate:
                        digest = candidate
                    break

        show_body = self._parse_body_without_request(
            await self._post("/api/show", {"model": self._model})
        )
        details = show_body.get("details")
        details = details if isinstance(details, dict) else {}
        return ModelInfo(
            model=self._model,
            digest=digest,
            quantization=self._string(details, "quantization_level"),
            parameter_size=self._string(details, "parameter_size"),
            family=self._string(details, "family"),
            format=self._string(details, "format"),
        )

    async def unload_model(self) -> bool:
        """Ask the engine to release the model (keep_alive=0); never deletes it."""
        try:
            response = await self._client.post(
                "/api/generate",
                json={"model": self._model, "keep_alive": 0},
                timeout=self._health_timeout_seconds,
            )
        except httpx.TimeoutException:
            raise ProviderTimeoutError(self.name, _REQUEST_ID) from None
        except httpx.HTTPError:
            raise ProviderUnavailableError(self.name, _REQUEST_ID) from None
        self._raise_for_status_without_request(response)
        body = self._parse_body_without_request(response)
        return body.get("done") is True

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
                "num_ctx": self._context_tokens,
                "num_predict": min(request.max_output_tokens, self._max_output_tokens),
            },
        }

    async def _get(self, path: str) -> httpx.Response:
        try:
            response = await self._client.get(path, timeout=self._health_timeout_seconds)
        except httpx.TimeoutException:
            raise ProviderTimeoutError(self.name, _REQUEST_ID) from None
        except httpx.HTTPError:
            raise ProviderUnavailableError(self.name, _REQUEST_ID) from None
        self._raise_for_status_without_request(response)
        return response

    async def _post(self, path: str, payload: dict[str, Any]) -> httpx.Response:
        try:
            response = await self._client.post(
                path, json=payload, timeout=self._health_timeout_seconds
            )
        except httpx.TimeoutException:
            raise ProviderTimeoutError(self.name, _REQUEST_ID) from None
        except httpx.HTTPError:
            raise ProviderUnavailableError(self.name, _REQUEST_ID) from None
        self._raise_for_status_without_request(response)
        return response

    def _model_present(self, body: object) -> bool:
        if not isinstance(body, dict):
            return False
        models = body.get("models")
        if not isinstance(models, list):
            return False
        return any(
            isinstance(entry, dict) and entry.get("name") == self._model for entry in models
        )

    @staticmethod
    def _string(body: dict[str, Any], key: str) -> str | None:
        value = body.get(key)
        return value if isinstance(value, str) and value else None

    @staticmethod
    def _duration_ms(value: object) -> float | None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        number = float(value)
        if not math.isfinite(number) or number < 0:
            return None
        return number / 1_000_000

    @classmethod
    def _tokens_per_second(cls, body: dict[str, Any]) -> float | None:
        count = body.get("eval_count")
        duration = body.get("eval_duration")
        if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
            return None
        milliseconds = cls._duration_ms(duration)
        if milliseconds is None or milliseconds <= 0:
            return None
        return count / (milliseconds / 1000)

    def _raise_for_status(self, response: httpx.Response, request: ChatRequest) -> None:
        status = response.status_code
        if status < 400:
            return
        if status >= 500:
            raise ProviderUnavailableError(self.name, request.request_id)
        if status in (401, 403, 404):
            raise ProviderConfigurationError(self.name, request.request_id)
        raise ProviderResponseError(self.name, request.request_id)

    def _raise_for_status_without_request(self, response: httpx.Response) -> None:
        status = response.status_code
        if status < 400:
            return
        if status >= 500:
            raise ProviderUnavailableError(self.name, _REQUEST_ID)
        if status in (401, 403, 404):
            raise ProviderConfigurationError(self.name, _REQUEST_ID)
        raise ProviderResponseError(self.name, _REQUEST_ID)

    def _parse_body(self, response: httpx.Response, request: ChatRequest) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            raise ProviderResponseError(self.name, request.request_id) from None
        if not isinstance(body, dict):
            raise ProviderResponseError(self.name, request.request_id)
        return body

    def _parse_body_without_request(self, response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            raise ProviderResponseError(self.name, _REQUEST_ID) from None
        if not isinstance(body, dict):
            raise ProviderResponseError(self.name, _REQUEST_ID)
        return body
