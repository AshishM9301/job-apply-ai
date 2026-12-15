"""Environment contract tests for the AI settings (T-004)."""

import logging
from collections.abc import Iterator

import pytest

from api.main import create_app
from config.durations import MAX_DURATION_SECONDS, parse_duration
from config.settings import ConfigurationError, Settings, get_settings, load_settings

SENTINEL = "CANARY_SECRET_VALUE_do_not_log"

_SHARED_REQUIRED = (
    "APPLYSMART_REDIS_URL",
    "APPLYSMART_INTERNAL_HMAC_SECRET",
)

_CONTRACT_VARIABLES = (
    "APPLYSMART_APP_ENV",
    "APPLYSMART_LOG_LEVEL",
    "APPLYSMART_REDIS_URL",
    "APPLYSMART_INTERNAL_HMAC_SECRET",
    "APPLYSMART_RESULT_RETENTION",
    "APPLYSMART_AI_INFERENCE_PROVIDER",
    "APPLYSMART_AI_INFERENCE_BASE_URL",
    "APPLYSMART_AI_INFERENCE_CONTEXT_TOKENS",
    "APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS",
    "APPLYSMART_AI_INFERENCE_HEALTH_TIMEOUT",
    "APPLYSMART_AI_INFERENCE_TIMEOUT",
    "APPLYSMART_AI_JOB_DEADLINE",
)


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in _CONTRACT_VARIABLES + (
        "APPLYSMART_AI_APP_ENV",
        "APPLYSMART_AI_LOG_LEVEL",
        "APPLYSMART_AI_INFERENCE_TIMEOUT_SECONDS",
        "APPLYSMART_AI_JOB_DEADLINE_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _set_production_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_APP_ENV", "production")
    monkeypatch.setenv("APPLYSMART_REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setenv("APPLYSMART_INTERNAL_HMAC_SECRET", "a" * 32)


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("90s", 90),
        ("30m", 1800),
        ("12h", 43200),
        ("1d", 86400),
        ("45", 45),
        (" 90s ", 90),
        (45, 45),
    ],
)
def test_parse_duration_accepts(value: str | int, seconds: int) -> None:
    assert parse_duration(value) == seconds


@pytest.mark.parametrize(
    "value",
    ["0", "0s", "-5", "abc", "10w", "1.5h", "", 0, -1, MAX_DURATION_SECONDS + 1],
)
def test_parse_duration_rejects(value: str | int) -> None:
    with pytest.raises(ValueError):
        parse_duration(value)


def test_shared_variables_are_read_from_unprefixed_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APPLYSMART_APP_ENV", "test")
    monkeypatch.setenv("APPLYSMART_LOG_LEVEL", "WARNING")
    monkeypatch.setenv("APPLYSMART_REDIS_URL", "redis://127.0.0.1:6379/0")
    monkeypatch.setenv("APPLYSMART_INTERNAL_HMAC_SECRET", "a" * 32)
    monkeypatch.setenv("APPLYSMART_RESULT_RETENTION", "15m")

    settings = Settings()

    assert settings.app_env == "test"
    assert settings.log_level == "WARNING"
    assert settings.redis_url is not None
    assert settings.redis_url.get_secret_value() == "redis://127.0.0.1:6379/0"
    assert settings.internal_hmac_secret is not None
    assert settings.result_retention == 900


def test_alias_precedence_prefers_unprefixed_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_APP_ENV", "test")
    monkeypatch.setenv("APPLYSMART_AI_APP_ENV", "production")
    assert Settings().app_env == "test"


def test_legacy_prefixed_names_still_parse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_APP_ENV", "test")
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_TIMEOUT_SECONDS", "120")
    settings = Settings()
    assert settings.app_env == "test"
    assert settings.inference_timeout_seconds == 120


def test_inference_timeout_prefers_contract_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_TIMEOUT", "45s")
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_TIMEOUT_SECONDS", "120")
    assert Settings().inference_timeout_seconds == 45


def test_defaults_apply_to_an_empty_environment() -> None:
    settings = Settings()
    assert settings.app_env == "development"
    assert settings.log_level == "INFO"
    assert settings.result_retention == 1800
    assert settings.inference_timeout_seconds == 90
    assert settings.job_deadline_seconds == 240


@pytest.mark.parametrize("missing_name", _SHARED_REQUIRED)
def test_production_requires_shared_secrets(
    monkeypatch: pytest.MonkeyPatch, missing_name: str
) -> None:
    _set_production_base(monkeypatch)
    monkeypatch.delenv(missing_name)

    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()

    assert missing_name in str(excinfo.value)


def test_inference_base_url_required_for_non_mock_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_PROVIDER", "ollama")

    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()

    assert "inference_base_url" in str(excinfo.value)


@pytest.mark.parametrize(
    ("name", "value", "field"),
    [
        ("APPLYSMART_APP_ENV", "CANARY_INVALID_VALUE", "app_env"),
        ("APPLYSMART_RESULT_RETENTION", "0", "result_retention"),
        ("APPLYSMART_AI_INFERENCE_TIMEOUT", "not-a-duration", "inference_timeout_seconds"),
        ("APPLYSMART_AI_JOB_DEADLINE", "-5", "job_deadline_seconds"),
    ],
)
def test_invalid_values_name_the_variable_not_the_value(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str, field: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()

    message = str(excinfo.value)
    assert field in message
    assert name in message
    assert value not in message


def test_safe_dict_redacts_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_REDIS_URL", f"redis://:{SENTINEL}@127.0.0.1:6379/0")
    monkeypatch.setenv("APPLYSMART_INTERNAL_HMAC_SECRET", SENTINEL + "-" + "a" * 32)

    safe = Settings().to_safe_dict()

    assert safe["redis_url"] == "[REDACTED]"
    assert safe["internal_hmac_secret"] == "[REDACTED]"
    assert SENTINEL not in str(safe)


def test_startup_summary_is_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[dict[str, object]] = []

    def capture(level: str, event: str, fields: dict[str, object] | None = None) -> None:
        events.append({"level": level, "event": event, "fields": fields or {}})

    monkeypatch.setattr("api.main.log_event", capture)
    monkeypatch.setenv("APPLYSMART_REDIS_URL", f"redis://:{SENTINEL}@127.0.0.1:6379/0")
    monkeypatch.setenv("APPLYSMART_INTERNAL_HMAC_SECRET", SENTINEL + "-" + "a" * 32)

    create_app()

    startup = [event for event in events if event["event"] == "config.loaded"]
    assert len(startup) == 1
    serialized = str(startup[0])
    assert SENTINEL not in serialized
    assert "redis://" not in serialized
    counts = startup[0]["fields"]["counts"]
    assert isinstance(counts, dict)
    assert counts["redisConfigured"] == 1
    assert counts["hmacConfigured"] == 1


def test_startup_summary_lists_missing_production_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[dict[str, object]] = []

    def capture(level: str, event: str, fields: dict[str, object] | None = None) -> None:
        events.append({"level": level, "event": event, "fields": fields or {}})

    monkeypatch.setattr("api.main.log_event", capture)
    create_app()

    startup = [event for event in events if event["event"] == "config.loaded"]
    assert len(startup) == 1
    counts = startup[0]["fields"]["counts"]
    assert isinstance(counts, dict)
    assert counts["missingProductionRequired"] == len(_SHARED_REQUIRED)
    assert counts["redisConfigured"] == 0
    assert counts["hmacConfigured"] == 0


def test_inference_url_userinfo_is_rejected_without_echo(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # T-014A tightened the endpoint contract: userinfo is now invalid input.
    sentinel = "SUPERSECRET"
    monkeypatch.setenv(
        "APPLYSMART_AI_INFERENCE_BASE_URL", f"http://user:{sentinel}@inference:11434"
    )
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    message = str(excinfo.value)
    assert "inference_base_url" in message
    assert sentinel not in message

    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_BASE_URL", "http://inference:11434")
    safe = Settings().to_safe_dict()
    with caplog.at_level(logging.INFO, logger="applysmart.ai.config"):
        create_app()
    assert safe["inference_base_url"] == "http://inference:11434/"
    assert sentinel not in str(safe)
    assert sentinel not in caplog.text
    assert "user" not in str(safe["inference_base_url"])


def test_unknown_ai_variable_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_UNKNOWN_SETTING", SENTINEL)

    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()

    message = str(excinfo.value)
    assert "APPLYSMART_AI_UNKNOWN_SETTING" in message
    assert SENTINEL not in message


def test_known_ai_variable_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_INFERENCE_PROVIDER", "mock")
    assert load_settings().inference_provider == "mock"


def test_web_only_variable_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_PUBLIC_ORIGIN", "http://127.0.0.1:3000")
    assert load_settings().app_env == "development"
