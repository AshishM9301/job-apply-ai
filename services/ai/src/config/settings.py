"""Typed environment configuration for the AI service."""

from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigurationError(Exception):
    """Raised when configuration is invalid.

    The message names the offending field(s) only; it never contains the
    supplied value, an environment dump, or a secret.
    """


class Settings(BaseSettings):
    """Minimal AI service settings.

    T-004 owns the full environment contract. Every value has a safe default so
    the service can start without any environment variables.
    """

    model_config = SettingsConfigDict(env_prefix="APPLYSMART_AI_", extra="forbid")

    app_env: Literal["development", "test", "production"] = "development"
    service_name: str = "ai"
    service_version: str = "0.1.0"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    inference_provider: Literal["mock", "ollama", "vllm"] = "mock"
    inference_base_url: AnyHttpUrl | None = None
    inference_timeout_seconds: int = Field(default=90, gt=0)
    job_deadline_seconds: int = Field(default=240, gt=0)


def load_settings() -> Settings:
    """Load settings, converting validation errors into a value-free error."""
    try:
        return Settings()
    except ValidationError as exc:
        field_names = sorted({str(error["loc"][0]) for error in exc.errors() if error.get("loc")})
        raise ConfigurationError(
            "Invalid configuration for field(s): " + ", ".join(field_names)
        ) from None


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings.

    Tests override it with ``get_settings.cache_clear()`` plus monkeypatched
    environment variables.
    """
    return load_settings()
