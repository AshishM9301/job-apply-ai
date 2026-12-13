"""Health and readiness routes."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from api.readiness import ReadinessRegistry

router = APIRouter()


@router.get("/internal/v1/health")
async def health(request: Request) -> JSONResponse:
    """Liveness payload: no environment, host, or dependency details."""
    settings = request.app.state.settings
    return JSONResponse(
        {
            "status": "ok",
            "service": settings.service_name,
            "version": settings.service_version,
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Readiness: 200 when every registered check passes, 503 otherwise."""
    registry: ReadinessRegistry = request.app.state.readiness
    if await registry.run():
        return JSONResponse({"status": "ready"}, headers={"Cache-Control": "no-store"})
    return JSONResponse(
        {"status": "not_ready"},
        status_code=503,
        headers={"Cache-Control": "no-store"},
    )
