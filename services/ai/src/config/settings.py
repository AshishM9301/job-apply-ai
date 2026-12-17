"""Typed environment configuration for the AI service."""

from __future__ import annotations

import os
from collections.abc import Mapping
from functools import lru_cache
from typing import Any, Literal

from pydantic import (
    AliasChoices,
    AnyHttpUrl,
    Field,
    SecretStr,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from config.durations import MAX_DURATION_SECONDS, parse_duration

REDACTED = "[REDACTED]"

_ENV_PREFIX = "APPLYSMART_AI_"

_MIN_SECRET_LENGTH = 32

# Only these hosts may receive an internal inference URL (T-014A, D-040).
_ALLOWED_INFERENCE_HOSTS = frozenset(
    {"host.docker.internal", "127.0.0.1", "localhost", "inference"}
)

# Contract environment variable for each field, used in value-free errors.
_FIELD_ENV_NAMES: dict[str, str] = {
    "app_env": "APPLYSMART_APP_ENV",
    "log_level": "APPLYSMART_LOG_LEVEL",
    "redis_url": "APPLYSMART_REDIS_URL",
    "internal_hmac_secret": "APPLYSMART_INTERNAL_HMAC_SECRET",
    "result_retention": "APPLYSMART_RESULT_RETENTION",
    "inference_provider": "APPLYSMART_AI_INFERENCE_PROVIDER",
    "inference_model": "APPLYSMART_AI_INFERENCE_MODEL",
    "inference_max_retries": "APPLYSMART_AI_INFERENCE_MAX_RETRIES",
    "inference_retry_backoff_ms": "APPLYSMART_AI_INFERENCE_RETRY_BACKOFF_MS",
    "inference_base_url": "APPLYSMART_AI_INFERENCE_BASE_URL",
    "inference_context_tokens": "APPLYSMART_AI_INFERENCE_CONTEXT_TOKENS",
    "inference_max_output_tokens": "APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS",
    "inference_health_timeout_seconds": "APPLYSMART_AI_INFERENCE_HEALTH_TIMEOUT",
    "inference_timeout_seconds": "APPLYSMART_AI_INFERENCE_TIMEOUT",
    "job_deadline_seconds": "APPLYSMART_AI_JOB_DEADLINE",
    "active_jobs_cap": "APPLYSMART_RATE_LIMIT_SESSION_ACTIVE",
    "queue_depth_cap": "APPLYSMART_AI_QUEUE_DEPTH_CAP",
    "job_lease_seconds": "APPLYSMART_AI_JOB_LEASE_SECONDS",
}


class ConfigurationError(Exception):
    """Raised when configuration is invalid.

    The message names the offending field(s) only; it never contains the
    supplied value, an environment dump, or a secret.
    """


class Settings(BaseSettings):
    """AI service settings for the shared environment contract.

    Shared variables use their unprefixed ``APPLYSMART_<NAME>`` aliases; the
    T-003 prefixed names remain accepted as fallbacks. Fields are ordered so
    that cross-field validation can rely on earlier values.
    """

    model_config = SettingsConfigDict(env_prefix="APPLYSMART_AI_", extra="forbid")

    app_env: Literal["development", "test", "production"] = Field(
        default="development",
        validation_alias=AliasChoices("APPLYSMART_APP_ENV", "APPLYSMART_AI_APP_ENV"),
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        validation_alias=AliasChoices("APPLYSMART_LOG_LEVEL", "APPLYSMART_AI_LOG_LEVEL"),
    )
    redis_url: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("APPLYSMART_REDIS_URL"),
    )
    internal_hmac_secret: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("APPLYSMART_INTERNAL_HMAC_SECRET"),
    )
    result_retention: int = Field(
        default=1800,
        gt=0,
        le=MAX_DURATION_SECONDS,
        validation_alias=AliasChoices("APPLYSMART_RESULT_RETENTION"),
    )

    service_name: str = "ai"
    service_version: str = "0.1.0"

    inference_provider: Literal["mock", "ollama", "vllm"] = "mock"
    inference_model: str | None = None
    inference_base_url: AnyHttpUrl | None = None
    inference_context_tokens: int = Field(
        default=8192,
        ge=512,
        le=131072,
        validation_alias=AliasChoices("APPLYSMART_AI_INFERENCE_CONTEXT_TOKENS"),
    )
    inference_max_output_tokens: int = Field(
        default=2048,
        ge=1,
        le=8192,
        validation_alias=AliasChoices("APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS"),
    )
    inference_health_timeout_seconds: int = Field(
        default=5,
        ge=1,
        le=60,
        validation_alias=AliasChoices("APPLYSMART_AI_INFERENCE_HEALTH_TIMEOUT"),
    )
    inference_max_retries: int = Field(default=0, ge=0, le=2)
    inference_retry_backoff_ms: int = Field(default=200, gt=0, le=5000)
    inference_timeout_seconds: int = Field(
        default=90,
        gt=0,
        le=MAX_DURATION_SECONDS,
        validation_alias=AliasChoices(
            "APPLYSMART_AI_INFERENCE_TIMEOUT",
            "APPLYSMART_AI_INFERENCE_TIMEOUT_SECONDS",
        ),
    )
    job_deadline_seconds: int = Field(
        default=240,
        gt=0,
        le=MAX_DURATION_SECONDS,
        validation_alias=AliasChoices(
            "APPLYSMART_AI_JOB_DEADLINE",
            "APPLYSMART_AI_JOB_DEADLINE_SECONDS",
        ),
    )
    active_jobs_cap: int = Field(
        default=2,
        gt=0,
        le=100,
        validation_alias=AliasChoices("APPLYSMART_RATE_LIMIT_SESSION_ACTIVE"),
    )
    queue_depth_cap: int = Field(
        default=16,
        gt=0,
        le=10_000,
        validation_alias=AliasChoices("APPLYSMART_AI_QUEUE_DEPTH_CAP"),
    )
    job_lease_seconds: int = Field(
        default=30,
        gt=0,
        le=600,
        validation_alias=AliasChoices("APPLYSMART_AI_JOB_LEASE_SECONDS"),
    )

    @field_validator(
        "result_retention",
        "inference_timeout_seconds",
        "job_deadline_seconds",
        "job_lease_seconds",
        mode="before",
    )
    @classmethod
    def _parse_duration_fields(cls, value: Any) -> Any:
        if isinstance(value, str | int) and not isinstance(value, bool):
            return parse_duration(value)
        return value

    @field_validator("active_jobs_cap", "queue_depth_cap", mode="before")
    @classmethod
    def _parse_count_fields(cls, value: Any) -> Any:
        # Counts are bounded integers, never duration strings or coerced floats.
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
        return value

    @field_validator("job_lease_seconds")
    @classmethod
    def _lease_within_deadline(cls, value: int, info: ValidationInfo) -> int:
        deadline = info.data.get("job_deadline_seconds")
        if deadline is not None and value > deadline:
            raise ValueError("must not exceed job_deadline_seconds")
        return value

    @field_validator("redis_url", "internal_hmac_secret")
    @classmethod
    def _validate_optional_secret(
        cls, value: SecretStr | None, info: ValidationInfo
    ) -> SecretStr | None:
        if value is not None:
            raw = value.get_secret_value()
            if not raw:
                value = None
            elif info.field_name == "internal_hmac_secret" and len(raw) < _MIN_SECRET_LENGTH:
                raise ValueError(f"must be at least {_MIN_SECRET_LENGTH} characters")
            elif info.field_name == "redis_url" and not raw.startswith(("redis://", "rediss://")):
                raise ValueError("must be a redis:// or rediss:// URL")
        if value is None and info.data.get("app_env") == "production":
            raise ValueError("is required in production")
        return value

    @field_validator("inference_model")
    @classmethod
    def _require_model_for_real_provider(
        cls, value: str | None, info: ValidationInfo
    ) -> str | None:
        if value is not None and not value.strip():
            value = None
        if value is None and info.data.get("inference_provider") != "mock":
            raise ValueError("is required when the inference provider is not mock")
        return value

    @field_validator("inference_base_url")
    @classmethod
    def _require_base_url_for_real_provider(
        cls, value: AnyHttpUrl | None, info: ValidationInfo
    ) -> AnyHttpUrl | None:
        if value is None and info.data.get("inference_provider") != "mock":
            raise ValueError("is required when the inference provider is not mock")
        return value

    @field_validator("inference_base_url")
    @classmethod
    def _allowlist_inference_base_url(cls, value: AnyHttpUrl | None) -> AnyHttpUrl | None:
        """Reject foreign hosts, userinfo, query, and fragment without echoing."""
        if value is None:
            return value
        if (
            value.scheme not in ("http", "https")
            or value.host not in _ALLOWED_INFERENCE_HOSTS
            or value.username is not None
            or value.password is not None
            or value.query
            or value.fragment
        ):
            # Names the variable only; never the supplied URL.
            raise ValueError("must use an allowlisted inference endpoint")
        return value

    @field_validator("inference_max_output_tokens")
    @classmethod
    def _validate_output_token_bound(cls, value: int, info: ValidationInfo) -> int:
        context = info.data.get("inference_context_tokens")
        if context is not None and value > context:
            raise ValueError("must not exceed inference_context_tokens")
        return value

    def to_safe_dict(self) -> dict[str, str | int | None]:
        """Return loggable values: secrets are redacted, never the raw env."""
        return {
            "app_env": self.app_env,
            "log_level": self.log_level,
            "inference_provider": self.inference_provider,
            "inference_model": self.inference_model,
            "inference_max_retries": self.inference_max_retries,
            "inference_retry_backoff_ms": self.inference_retry_backoff_ms,
            "inference_context_tokens": self.inference_context_tokens,
            "inference_max_output_tokens": self.inference_max_output_tokens,
            "inference_health_timeout_seconds": self.inference_health_timeout_seconds,
            "inference_base_url": (
                _safe_url(self.inference_base_url)
                if self.inference_base_url is not None
                else None
            ),
            "inference_timeout_seconds": self.inference_timeout_seconds,
            "job_deadline_seconds": self.job_deadline_seconds,
            "active_jobs_cap": self.active_jobs_cap,
            "queue_depth_cap": self.queue_depth_cap,
            "job_lease_seconds": self.job_lease_seconds,
            "result_retention": self.result_retention,
            "redis_url": REDACTED if self.redis_url is not None else None,
            "internal_hmac_secret": REDACTED if self.internal_hmac_secret is not None else None,
        }

    def missing_production_required(self) -> list[str]:
        """Names (never values) of production-required variables that are unset."""
        missing: list[str] = []
        if self.redis_url is None:
            missing.append("APPLYSMART_REDIS_URL")
        if self.internal_hmac_secret is None:
            missing.append("APPLYSMART_INTERNAL_HMAC_SECRET")
        return missing


def _known_ai_variables() -> set[str]:
    """Every environment name the settings model can consume."""
    known: set[str] = set()
    for name, field in Settings.model_fields.items():
        alias = field.validation_alias
        if isinstance(alias, AliasChoices):
            known.update(choice for choice in alias.choices if isinstance(choice, str))
        elif isinstance(alias, str):
            known.add(alias)
        else:
            known.add(_ENV_PREFIX + name.upper())
    return known


def _unknown_ai_variables(environ: Mapping[str, str] | None = None) -> list[str]:
    """AI-prefixed variables that no setting declares; other prefixes are ignored."""
    source = os.environ if environ is None else environ
    known = _known_ai_variables()
    return sorted(
        name for name in source if name.startswith(_ENV_PREFIX) and name not in known
    )


def _safe_url(url: AnyHttpUrl) -> str:
    """Log scheme, host, port, and path only; URL userinfo is never emitted."""
    port = f":{url.port}" if url.port is not None else ""
    return f"{url.scheme}://{url.host}{port}{url.path}"


def load_settings() -> Settings:
    """Load settings, converting validation errors into a value-free error."""
    unknown = _unknown_ai_variables()
    if unknown:
        raise ConfigurationError(
            "Invalid configuration for variable(s): " + ", ".join(unknown)
        )
    try:
        return Settings()
    except ValidationError as exc:
        field_names = sorted({str(error["loc"][0]) for error in exc.errors() if error.get("loc")})
        described = ", ".join(_describe(name) for name in field_names)
        raise ConfigurationError("Invalid configuration for field(s): " + described) from None


def _describe(name: str) -> str:
    """Pair a field name with its contract variable, whichever the error used."""
    if name in _FIELD_ENV_NAMES:
        return f"{name} ({_FIELD_ENV_NAMES[name]})"
    for field, env_name in _FIELD_ENV_NAMES.items():
        if env_name == name:
            return f"{name} ({field})"
    return name


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings.

    Tests override it with ``get_settings.cache_clear()`` plus monkeypatched
    environment variables.
    """
    return load_settings()
