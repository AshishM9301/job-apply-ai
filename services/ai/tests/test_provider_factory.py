"""Provider factory and inference configuration (T-014)."""

import asyncio

import pytest

from config.settings import ConfigurationError, Settings, load_settings
from models.errors import ProviderConfigurationError
from models.factory import create_provider
from models.mock import MockProvider
from models.ollama import OllamaProvider


def test_factory_selects_mock() -> None:
    provider = create_provider(Settings())
    assert isinstance(provider, MockProvider)
    assert provider.name == "mock"


def test_factory_selects_ollama() -> None:
    settings = Settings(
        inference_provider="ollama",
        inference_base_url="http://127.0.0.1:11434",
        inference_model="qwen3:8b",
        inference_max_retries=1,
    )
    provider = create_provider(settings)
    assert isinstance(provider, OllamaProvider)
    assert provider.name == "ollama"
    asyncio.run(provider.aclose())


def test_vllm_is_deferred() -> None:
    settings = Settings(
        inference_provider="vllm",
        inference_base_url="http://127.0.0.1:11434",
        inference_model="qwen3:8b",
    )
    with pytest.raises(ProviderConfigurationError) as excinfo:
        create_provider(settings)
    assert excinfo.value.code == "E_PROVIDER_CONFIGURATION"
    assert "D-009" in str(excinfo.value)


def test_factory_requires_ollama_fields() -> None:
    incomplete = Settings.model_construct(
        inference_provider="ollama", inference_base_url=None, inference_model=None
    )
    with pytest.raises(ProviderConfigurationError):
        create_provider(incomplete)


def test_model_is_required_for_non_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_PROVIDER", "ollama")
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_BASE_URL", "http://127.0.0.1:11434")
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    assert "inference_model" in str(excinfo.value)
    assert "APPLYSMART_AI_INFERENCE_MODEL" in str(excinfo.value)


def test_invalid_retry_count_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_MAX_RETRIES", "3")
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    assert "inference_max_retries" in str(excinfo.value)


def test_retry_defaults() -> None:
    settings = Settings()
    assert settings.inference_max_retries == 0
    assert settings.inference_retry_backoff_ms == 200
    assert settings.inference_model is None
