"""FastAPI application factory and uvicorn entry point."""

import logging
import time
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.errors import (
    http_exception_handler,
    job_input_invalid_handler,
    job_not_found_handler,
    job_rate_limited_handler,
    job_unavailable_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from api.middleware import RequestIdMiddleware
from api.readiness import ReadinessRegistry
from api.routes.health import router as health_router
from api.routes.jobs import router as jobs_router
from config.settings import ConfigurationError, Settings, get_settings
from observability.logger import configure_logging, log_event
from security.auth import InternalAuthMiddleware
from security.nonce import InMemoryNonceStore, NonceStore, RedisNonceStore
from storage.jobs import (
    JobApiStore,
    JobApiUnavailableError,
    JobInputInvalidError,
    JobNotFoundError,
    JobRateLimitedError,
)


def _safe_counts(settings: Settings) -> dict[str, int]:
    """Preserve the safe config summary as numeric counts; no values or URLs."""
    summary: dict[str, Any] = settings.to_safe_dict()

    def number(key: str) -> int:
        value = summary.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return 0
        return value

    return {
        "missingProductionRequired": len(settings.missing_production_required()),
        "resultRetention": number("result_retention"),
        "inferenceTimeoutSeconds": number("inference_timeout_seconds"),
        "jobDeadlineSeconds": number("job_deadline_seconds"),
        "inferenceMaxRetries": number("inference_max_retries"),
        "inferenceRetryBackoffMs": number("inference_retry_backoff_ms"),
        "inferenceContextTokens": number("inference_context_tokens"),
        "inferenceMaxOutputTokens": number("inference_max_output_tokens"),
        "inferenceHealthTimeoutSeconds": number("inference_health_timeout_seconds"),
        "redisConfigured": int(settings.redis_url is not None),
        "hmacConfigured": int(settings.internal_hmac_secret is not None),
    }


def _load_settings() -> Settings:
    try:
        settings = get_settings()
    except ConfigurationError as exc:
        # Names the field(s) only; the supplied value never reaches stderr.
        raise SystemExit(str(exc)) from None
    return settings


def _suppress_server_text_logs() -> None:
    """Uvicorn text logs contain paths; only structured events may be emitted."""
    for name in ("uvicorn", "uvicorn.access", "uvicorn.error"):
        server_logger = logging.getLogger(name)
        server_logger.handlers.clear()
        server_logger.propagate = False
        server_logger.setLevel(logging.CRITICAL)


def _build_nonce_store(settings: Settings) -> NonceStore:
    """Redis in production; deterministic in-memory store when unconfigured."""
    if settings.redis_url is None:
        return InMemoryNonceStore()
    return RedisNonceStore(Redis.from_url(settings.redis_url.get_secret_value()))


def create_app(
    settings: Settings | None = None,
    *,
    nonce_store: NonceStore | None = None,
    now: Callable[[], float] | None = None,
    job_store: JobApiStore | None = None,
) -> FastAPI:
    """Build the AI service application.

    Interactive docs and OpenAPI are disabled in every environment. Internal
    routes are protected by HMAC middleware; request IDs are resolved before
    authentication.
    """
    app_settings = settings if settings is not None else _load_settings()
    _suppress_server_text_logs()
    configure_logging(app_settings.log_level)
    log_event(
        "INFO",
        "config.loaded",
        {"status": app_settings.app_env, "counts": _safe_counts(app_settings)},
    )
    app = FastAPI(
        title="ApplySmart AI",
        version=app_settings.service_version,
        debug=False,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = app_settings
    app.state.readiness = ReadinessRegistry()
    app.state.job_store = job_store
    app.state.nonce_store = (
        nonce_store if nonce_store is not None else _build_nonce_store(app_settings)
    )

    secret = (
        app_settings.internal_hmac_secret.get_secret_value()
        if app_settings.internal_hmac_secret is not None
        else None
    )
    # Added first: RequestIdMiddleware below becomes the outer layer, so a
    # well-formed request ID exists even on authentication failures.
    app.add_middleware(
        InternalAuthMiddleware,
        secret=secret,
        nonce_store=app.state.nonce_store,
        now=now or time.time,
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(JobNotFoundError, job_not_found_handler)
    app.add_exception_handler(JobInputInvalidError, job_input_invalid_handler)
    app.add_exception_handler(JobRateLimitedError, job_rate_limited_handler)
    app.add_exception_handler(JobApiUnavailableError, job_unavailable_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
    app.include_router(health_router)
    app.include_router(jobs_router)
    return app


app = create_app()
