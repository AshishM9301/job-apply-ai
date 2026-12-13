"""FastAPI application factory and uvicorn entry point."""

import logging

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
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


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the AI service application.

    Interactive docs and OpenAPI are disabled in every environment; no debug,
    admin, job, or inference route is mounted.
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
    app.add_middleware(RequestIdMiddleware)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
    app.include_router(health_router)
    return app


app = create_app()
