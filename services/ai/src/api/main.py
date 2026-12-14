"""FastAPI application factory and uvicorn entry point."""

import logging
import time
from collections.abc import Callable

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from redis.asyncio import Redis
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.errors import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from api.middleware import RequestIdMiddleware
from api.readiness import ReadinessRegistry
from api.routes.health import router as health_router
from config.settings import ConfigurationError, Settings, get_settings
from security.auth import InternalAuthMiddleware
from security.nonce import InMemoryNonceStore, NonceStore, RedisNonceStore

logger = logging.getLogger("applysmart.ai.config")


def _load_settings() -> Settings:
    try:
        settings = get_settings()
    except ConfigurationError as exc:
        # Names the field(s) only; the supplied value never reaches stderr.
        raise SystemExit(str(exc)) from None
    summary = " ".join(f"{name}={value}" for name, value in settings.to_safe_dict().items())
    logger.info(
        "config loaded %s missing_production_required=[%s]",
        summary,
        ", ".join(settings.missing_production_required()),
    )
    return settings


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
) -> FastAPI:
    """Build the AI service application.

    Interactive docs and OpenAPI are disabled in every environment; no debug,
    admin, job, or inference route is mounted. Internal routes are protected
    by HMAC middleware; request IDs are resolved before authentication.
    """
    app_settings = settings if settings is not None else _load_settings()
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
    app.add_exception_handler(Exception, unhandled_exception_handler)
    app.include_router(health_router)
    return app


app = create_app()
