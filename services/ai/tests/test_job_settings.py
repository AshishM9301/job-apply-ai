"""T-024A: bounded job concurrency/lease configuration with value-free errors."""

import pytest

from config.settings import ConfigurationError, Settings, load_settings


def test_job_setting_defaults() -> None:
    settings = Settings(APPLYSMART_AI_APP_ENV="test")
    assert settings.active_jobs_cap == 2
    assert settings.queue_depth_cap == 16
    assert settings.job_lease_seconds == 30
    summary = settings.to_safe_dict()
    assert summary["active_jobs_cap"] == 2
    assert summary["queue_depth_cap"] == 16
    assert summary["job_lease_seconds"] == 30


def test_count_overrides_are_positive_integers() -> None:
    settings = Settings(
        APPLYSMART_AI_APP_ENV="test",
        APPLYSMART_RATE_LIMIT_SESSION_ACTIVE="4",
        APPLYSMART_AI_QUEUE_DEPTH_CAP="32",
    )
    assert settings.active_jobs_cap == 4
    assert settings.queue_depth_cap == 32


def test_lease_override_is_bounded_duration() -> None:
    settings = Settings(
        APPLYSMART_AI_APP_ENV="test",
        APPLYSMART_AI_JOB_LEASE_SECONDS="45s",
    )
    assert settings.job_lease_seconds == 45


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("APPLYSMART_RATE_LIMIT_SESSION_ACTIVE", "0"),
        ("APPLYSMART_RATE_LIMIT_SESSION_ACTIVE", "-1"),
        ("APPLYSMART_RATE_LIMIT_SESSION_ACTIVE", "101"),
        ("APPLYSMART_RATE_LIMIT_SESSION_ACTIVE", "2s"),
        ("APPLYSMART_RATE_LIMIT_SESSION_ACTIVE", "1.5"),
        ("APPLYSMART_AI_QUEUE_DEPTH_CAP", "0"),
        ("APPLYSMART_AI_QUEUE_DEPTH_CAP", "10001"),
        ("APPLYSMART_AI_QUEUE_DEPTH_CAP", "16m"),
        ("APPLYSMART_AI_JOB_LEASE_SECONDS", "0s"),
        ("APPLYSMART_AI_JOB_LEASE_SECONDS", "601s"),
    ],
)
def test_invalid_job_settings_are_value_free(
    name: str, value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    message = str(excinfo.value)
    assert value not in message
    assert "CANARY" not in message


def test_lease_must_not_exceed_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPLYSMART_AI_JOB_LEASE_SECONDS", "300s")
    monkeypatch.setenv("APPLYSMART_AI_JOB_DEADLINE", "120s")
    with pytest.raises(ConfigurationError) as excinfo:
        load_settings()
    assert "job_lease_seconds" in str(excinfo.value)
