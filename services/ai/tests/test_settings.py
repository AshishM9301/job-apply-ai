"""Settings parsing and sanitized configuration errors."""

import pytest

from api.main import create_app
from config.settings import ConfigurationError, Settings, get_settings, load_settings


def test_valid_environment_parses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_APP_ENV", "test")
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_BASE_URL", "http://127.0.0.1:11434")
    settings = Settings()
    assert settings.app_env == "test"
    assert settings.inference_timeout_seconds == 30
    assert settings.inference_base_url is not None
    assert settings.inference_base_url.host == "127.0.0.1"
    assert settings.service_name == "ai"


def test_invalid_app_env_names_field_but_not_value(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = "CANARY_INVALID_VALUE"
    monkeypatch.setenv("APPLYSMART_AI_APP_ENV", sentinel)
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    message = str(excinfo.value)
    assert "app_env" in message
    assert sentinel not in message


def test_invalid_timeout_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_TIMEOUT_SECONDS", "0")
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    assert "inference_timeout_seconds" in str(excinfo.value)


def test_invalid_url_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = "CANARY_NOT_A_URL"
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_BASE_URL", sentinel)
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    message = str(excinfo.value)
    assert "inference_base_url" in message
    assert sentinel not in message


def test_startup_fails_fast_without_echoing_value(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel = "CANARY_STARTUP_VALUE"
    monkeypatch.setenv("APPLYSMART_AI_APP_ENV", sentinel)
    get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit) as excinfo:
            create_app()
    finally:
        get_settings.cache_clear()
    message = str(excinfo.value)
    assert "app_env" in message
    assert sentinel not in message


def test_get_settings_is_cached_and_clearable(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    try:
        monkeypatch.setenv("APPLYSMART_AI_SERVICE_NAME", "ai-cached")
        assert get_settings().service_name == "ai-cached"
        monkeypatch.setenv("APPLYSMART_AI_SERVICE_NAME", "ai-changed")
        assert get_settings().service_name == "ai-cached"
    finally:
        get_settings.cache_clear()
