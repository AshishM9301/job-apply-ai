"""Authenticated private job API routes (T-024, D-046).

Paths follow ``ARCHITECTURE.md`` section 6.3. Every route is protected by the
existing internal HMAC middleware; ownership is checked against the signed
session binding in the path or signed request body. No payload, key, binding,
handle, or driver text is returned or logged.
"""

from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Path, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from observability.metrics import snapshot
from schemas.jobs import (
    JobCancelRequest,
    JobCreated,
    JobLookupRequest,
    JobPurgeRequest,
    JobPurgeResponse,
    JobResult,
    JobStatus,
    JobSubmitRequest,
)
from storage.jobs import (
    JobApiStore,
    JobApiUnavailableError,
    JobInputInvalidError,
    RedisJobApiStore,
)

router = APIRouter()

BINDING_PATTERN = r"^[0-9a-f]{64}$"
JOB_ID_PATTERN = r"^job_[A-Za-z0-9_-]{16,54}$"


def _store(request: Request) -> JobApiStore:
    existing = getattr(request.app.state, "job_store", None)
    if existing is not None:
        return cast(JobApiStore, existing)
    settings = request.app.state.settings
    redis_url = settings.redis_url.get_secret_value() if settings.redis_url is not None else None
    if redis_url is None:
        raise JobApiUnavailableError()
    created = RedisJobApiStore.from_url(
        redis_url,
        active_cap=settings.active_jobs_cap,
        queue_cap=settings.queue_depth_cap,
        retry_window=settings.job_lease_seconds,
        result_retention=settings.result_retention,
    )
    request.app.state.job_store = created
    return created


async def _optional_json_body(request: Request) -> bytes:
    try:
        raw = await request.body()
    except Exception:
        raise JobInputInvalidError() from None
    return raw


async def _validate_lookup_body(
    request: Request, binding: str, job_id: str
) -> None:
    raw = await _optional_json_body(request)
    if not raw:
        return
    try:
        payload = JobLookupRequest.model_validate_json(raw)
    except (ValidationError, ValueError):
        raise JobInputInvalidError() from None
    if payload.session_binding != binding or payload.job_id != job_id:
        raise JobInputInvalidError()


@router.post(
    "/internal/v1/jobs",
    response_model=JobCreated,
    status_code=202,
)
async def submit_job(payload: JobSubmitRequest, request: Request) -> JobCreated:
    return await _store(request).submit(payload)


@router.get(
    "/internal/v1/sessions/{binding}/jobs/{jobId}",
    response_model=JobStatus,
)
async def get_job_status(
    request: Request,
    binding: str = Path(pattern=BINDING_PATTERN),
    jobId: str = Path(pattern=JOB_ID_PATTERN),
) -> JobStatus:
    await _validate_lookup_body(request, binding, jobId)
    return await _store(request).status(binding, jobId)


@router.get(
    "/internal/v1/sessions/{binding}/jobs/{jobId}/result",
    response_model=JobResult,
)
async def get_job_result(
    request: Request,
    binding: str = Path(pattern=BINDING_PATTERN),
    jobId: str = Path(pattern=JOB_ID_PATTERN),
) -> JobResult:
    await _validate_lookup_body(request, binding, jobId)
    return await _store(request).result(binding, jobId)


@router.post(
    "/internal/v1/jobs/{jobId}/cancel",
    response_model=JobStatus,
)
async def cancel_job(
    payload: JobCancelRequest,
    request: Request,
    jobId: str = Path(pattern=JOB_ID_PATTERN),
) -> JobStatus:
    if payload.job_id != jobId:
        raise JobInputInvalidError()
    return await _store(request).cancel(payload.session_binding, payload.job_id)


@router.post(
    "/internal/v1/sessions/{binding}/purge",
    response_model=JobPurgeResponse,
    response_model_exclude_none=True,
)
async def purge_session(
    request: Request,
    binding: str = Path(pattern=BINDING_PATTERN),
) -> JobPurgeResponse:
    raw = await _optional_json_body(request)
    if raw:
        try:
            payload = JobPurgeRequest.model_validate_json(raw)
        except (ValidationError, ValueError):
            raise JobInputInvalidError() from None
        if payload.session_binding != binding:
            raise JobInputInvalidError()
    return await _store(request).purge(binding)


@router.get("/internal/v1/metrics")
async def metrics() -> JSONResponse:
    return JSONResponse(snapshot(), headers={"Cache-Control": "no-store"})
