"""T-014A: bounded settings, endpoint allowlist, and Ollama engine capabilities.

All HTTP is offline via ``httpx.MockTransport``; no model is pulled, installed,
or called, and no benchmark or accuracy result is produced.
"""

import asyncio
import inspect
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import pytest

from config.settings import ConfigurationError, Settings, load_settings
from models import factory
from models.errors import (
    ProviderConfigurationError,
    ProviderResponseError,
)
from models.ollama import OllamaProvider
from models.types import ChatMessage, ChatRequest

URL_SENTINEL = "http://evil.example/CANARY_DO_NOT_ECHO"
PROMPT_SENTINEL = "CANARY_PROMPT_DO_NOT_LOG"
MODEL = "qwen3:8b"
Handler = Callable[[httpx.Request], httpx.Response]


def request(max_output_tokens: int = 64) -> ChatRequest:
    return ChatRequest(
        messages=[
            ChatMessage(role="system", content="be brief"),
            ChatMessage(role="user", content="hello resume"),
        ],
        max_output_tokens=max_output_tokens,
        timeout_ms=1500,
        request_id="req_native_0001",
    )


@dataclass
class Harness:
    recorded: list[httpx.Request]
    provider: OllamaProvider
    client: httpx.AsyncClient

    def run(self, coroutine: object) -> object:
        return asyncio.run(coroutine)  # type: ignore[arg-type]

    def close(self) -> None:
        asyncio.run(self.client.aclose())


def harness(handler: Handler, **overrides: object) -> Harness:
    recorded: list[httpx.Request] = []

    def capture(req: httpx.Request) -> httpx.Response:
        recorded.append(req)
        return handler(req)

    client = httpx.AsyncClient(
        base_url="http://host.docker.internal:11434",
        transport=httpx.MockTransport(capture),
    )
    provider = OllamaProvider(
        base_url="http://host.docker.internal:11434",
        model=MODEL,
        client=client,
        context_tokens=1024,
        max_output_tokens=32,
        health_timeout_seconds=2,
        **overrides,  # type: ignore[arg-type]
    )
    return Harness(recorded=recorded, provider=provider, client=client)


class TestSettings:
    def test_defaults(self) -> None:
        settings = Settings()
        assert settings.inference_context_tokens == 8192
        assert settings.inference_max_output_tokens == 2048
        assert settings.inference_health_timeout_seconds == 5

    @pytest.mark.parametrize(
        ("name", "bad"),
        [
            ("APPLYSMART_AI_INFERENCE_CONTEXT_TOKENS", "511"),
            ("APPLYSMART_AI_INFERENCE_CONTEXT_TOKENS", "131073"),
            ("APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS", "0"),
            ("APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS", "8193"),
            ("APPLYSMART_AI_INFERENCE_HEALTH_TIMEOUT", "0"),
            ("APPLYSMART_AI_INFERENCE_HEALTH_TIMEOUT", "61"),
        ],
    )
    def test_bounds_reject_out_of_range(
        self, monkeypatch: pytest.MonkeyPatch, name: str, bad: str
    ) -> None:
        sentinel = bad + "-CANARY"
        monkeypatch.setenv(name, sentinel)
        with pytest.raises(ConfigurationError) as excinfo:
            load_settings()
        message = str(excinfo.value)
        assert name in message or name.lower() in message.lower()
        assert sentinel not in message

    def test_output_cap_cannot_exceed_context(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APPLYSMART_AI_INFERENCE_CONTEXT_TOKENS", "512")
        monkeypatch.setenv("APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS", "8192")
        with pytest.raises(ConfigurationError) as excinfo:
            load_settings()
        assert "inference_max_output_tokens" in str(excinfo.value)

    @pytest.mark.parametrize(
        "host", ["host.docker.internal", "127.0.0.1", "localhost", "inference"]
    )
    def test_allowlisted_hosts(self, monkeypatch: pytest.MonkeyPatch, host: str) -> None:
        monkeypatch.setenv("APPLYSMART_AI_INFERENCE_BASE_URL", f"https://{host}:11434")
        settings = Settings()
        assert settings.inference_base_url is not None
        assert settings.inference_base_url.host == host

    @pytest.mark.parametrize(
        "url",
        [
            URL_SENTINEL,
            "http://host.docker.internal.evil.example:11434",
            "http://user:pw@host.docker.internal:11434",
            "ftp://host.docker.internal:11434",
            "http://inference:11434?x=1",
            "http://inference:11434#frag",
        ],
    )
    def test_rejected_endpoints_never_echo_url(
        self, monkeypatch: pytest.MonkeyPatch, url: str
    ) -> None:
        monkeypatch.setenv("APPLYSMART_AI_INFERENCE_BASE_URL", url)
        with pytest.raises(ConfigurationError) as excinfo:
            load_settings()
        message = str(excinfo.value)
        assert "inference_base_url" in message
        assert "CANARY" not in message
        assert "host.docker.internal.evil.example" not in message

    def test_unknown_ai_variable_still_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APPLYSMART_AI_UNKNOWN_T014A", PROMPT_SENTINEL)
        with pytest.raises(ConfigurationError) as excinfo:
            load_settings()
        assert "APPLYSMART_AI_UNKNOWN_T014A" in str(excinfo.value)
        assert PROMPT_SENTINEL not in str(excinfo.value)


class TestProviderCapabilities:
    def test_payload_uses_configured_context_and_smaller_output_cap(self) -> None:
        h = harness(lambda _req: httpx.Response(200, json={"message": {"content": "ok"}}))
        try:
            h.run(h.provider.chat(request(max_output_tokens=64)))
        finally:
            h.close()
        sent = json.loads(h.recorded[0].content)
        assert sent["options"]["num_ctx"] == 1024
        assert sent["options"]["num_predict"] == 32
        assert sent["stream"] is False
        assert sent["format"] == "json"

    def test_timings_are_converted_and_tokens_per_second_computed(self) -> None:
        body = {
            "model": MODEL,
            "message": {"content": "ok"},
            "eval_count": 25,
            "load_duration": 1_500_000_000,
            "prompt_eval_duration": 200_000_000,
            "eval_duration": 500_000_000,
        }
        h = harness(lambda _req: httpx.Response(200, json=body))
        try:
            response = h.run(h.provider.chat(request()))
        finally:
            h.close()
        assert response.load_ms == 1500.0
        assert response.prompt_eval_ms == 200.0
        assert response.generation_ms == 500.0
        assert response.tokens_per_second == 50.0

    def test_absent_timings_are_none_not_zero(self) -> None:
        h = harness(
            lambda _req: httpx.Response(200, json={"message": {"content": "ok"}})
        )
        try:
            response = h.run(h.provider.chat(request()))
        finally:
            h.close()
        assert response.load_ms is None
        assert response.prompt_eval_ms is None
        assert response.generation_ms is None
        assert response.tokens_per_second is None

    def test_health_reports_model_presence(self) -> None:
        h = harness(
            lambda req: httpx.Response(
                200,
                json={"version": "0.13.2"}
                if req.url.path.endswith("/api/version")
                else {"models": [{"name": MODEL, "digest": "sha256:abc"}]},
            )
        )
        try:
            status = h.run(h.provider.health())
        finally:
            h.close()
        assert status.reachable is True
        assert status.version == "0.13.2"
        assert status.model_present is True

    def test_health_reports_absent_model_without_pull(self) -> None:
        h = harness(
            lambda req: httpx.Response(
                200,
                json={"version": "1"}
                if req.url.path.endswith("/api/version")
                else {"models": []},
            )
        )
        try:
            status = h.run(h.provider.health())
        finally:
            h.close()
        assert status.reachable is True
        assert status.model_present is False
        assert all("/api/pull" not in str(req.url) for req in h.recorded)

    @pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
    def test_health_never_raises_for_engine_failure(self, error: type[Exception]) -> None:
        def handler(_req: httpx.Request) -> httpx.Response:
            raise error("failure")

        h = harness(handler)
        try:
            status = h.run(h.provider.health())
        finally:
            h.close()
        assert status.reachable is False
        assert status.model_present is False
        assert status.version is None

    def test_describe_model_returns_typed_metadata(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path.endswith("/api/tags"):
                return httpx.Response(
                    200, json={"models": [{"name": MODEL, "digest": "sha256:123"}]}
                )
            return httpx.Response(
                200,
                json={
                    "details": {
                        "quantization_level": "Q4_K_M",
                        "parameter_size": "8B",
                        "family": "qwen3",
                        "format": "gguf",
                    }
                },
            )

        h = harness(handler)
        try:
            info = h.run(h.provider.describe_model())
        finally:
            h.close()
        assert info.model == MODEL
        assert info.digest == "sha256:123"
        assert info.quantization == "Q4_K_M"
        assert info.parameter_size == "8B"
        assert info.family == "qwen3"
        assert info.format == "gguf"

    def test_describe_model_malformed_body_is_sanitized(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        h = harness(lambda _req: httpx.Response(200, text=PROMPT_SENTINEL))
        try:
            with (
                caplog.at_level(logging.WARNING),
                pytest.raises(ProviderResponseError) as excinfo,
            ):
                h.run(h.provider.describe_model())
        finally:
            h.close()
        assert PROMPT_SENTINEL not in str(excinfo.value)
        assert PROMPT_SENTINEL not in caplog.text

    def test_unload_sends_keep_alive_zero_and_no_prompt(self) -> None:
        h = harness(lambda _req: httpx.Response(200, json={"done": True}))
        try:
            assert h.run(h.provider.unload_model()) is True
        finally:
            h.close()
        sent = json.loads(h.recorded[0].content)
        assert sent == {"model": MODEL, "keep_alive": 0}
        assert "prompt" not in sent

    def test_unload_404_is_a_sanitized_error(self) -> None:
        h = harness(lambda _req: httpx.Response(404, text=PROMPT_SENTINEL))
        try:
            with pytest.raises(ProviderConfigurationError) as excinfo:
                h.run(h.provider.unload_model())
        finally:
            h.close()
        assert PROMPT_SENTINEL not in str(excinfo.value)

    def test_factory_is_the_only_url_source(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from pydantic import AnyHttpUrl

        monkeypatch.setenv("APPLYSMART_AI_INFERENCE_PROVIDER", "ollama")
        monkeypatch.setenv(
            "APPLYSMART_AI_INFERENCE_BASE_URL", "http://host.docker.internal:11434"
        )
        monkeypatch.setenv("APPLYSMART_AI_INFERENCE_MODEL", MODEL)
        settings = load_settings()
        provider = factory.create_provider(settings)
        assert isinstance(provider, OllamaProvider)
        assert "base_url" not in ChatRequest.model_fields
        assert "url" not in ChatRequest.model_fields
        source = inspect.getsource(factory)
        assert "ChatRequest" not in source
        assert "settings.inference_base_url" in source
        assert isinstance(settings.inference_base_url, AnyHttpUrl)
