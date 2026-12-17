"""Safe internal job API storage operations (T-024).

The API control plane reads only sanitized job metadata and terminal results
from Redis; raw input, session bindings, descriptors, buckets, and keys never
cross this interface. Ownership is checked inside Redis by the signed session
binding, and foreign/missing/expired jobs produce the same safe not-found
outcome. Submission and cancellation reuse the verified T-024B/T-024C storage
boundaries.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol, cast

from pydantic import ValidationError
from redis.asyncio import Redis

from schemas.errors import ErrorBody
from schemas.jobs import (
    JobCreated,
    JobPurgeResponse,
    JobResult,
    JobState,
    JobStatus,
    JobSubmitRequest,
)
from storage import keys
from storage.admission import (
    AdmissionRequest,
    AdmissionUnavailable,
    MemoryAdmission,
    RedisAdmission,
    RedisAdmissionClient,
)
from storage.ttl import RESULT_HARD_CAP_SECONDS, result_ttl
from storage.worker import (
    CancelOutcome,
    JobRecord,
    RedisWorkerStore,
    WorkerRedisClient,
    WorkerUnavailable,
)

PURGE_RETRY_AFTER_SECONDS = 30
PURGE_MAX_KEYS = 500
PURGE_MAX_ITERATIONS = 50


class JobNotFoundError(Exception):
    """Foreign, missing, expired, or not-yet-available resource (non-enumerating)."""

    def __init__(self) -> None:
        super().__init__("Not found.")
        self.name = "JobNotFoundError"


class JobInputInvalidError(Exception):
    """Invalid request identity or handle; no values or keys are echoed."""

    def __init__(self) -> None:
        super().__init__("The request was invalid.")
        self.name = "JobInputInvalidError"


class JobRateLimitedError(Exception):
    """Bounded active/queue/quota rejection with a safe retry hint."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many requests. Try again shortly.")
        self.name = "JobRateLimitedError"
        self.retry_after_seconds = max(1, min(60, retry_after_seconds))


class JobApiUnavailableError(Exception):
    """Safe storage/control-plane failure; never carries driver text or keys."""

    def __init__(self) -> None:
        super().__init__("The service is unavailable. Try again shortly.")
        self.name = "JobApiUnavailableError"


@dataclass(frozen=True)
class JobSnapshot:
    status: JobStatus
    result_json: str | None = None


class JobApiStore(Protocol):
    async def submit(self, request: JobSubmitRequest) -> JobCreated: ...

    async def status(self, binding: str, job_id: str) -> JobStatus: ...

    async def result(self, binding: str, job_id: str) -> JobResult: ...

    async def cancel(self, binding: str, job_id: str) -> JobStatus: ...

    async def purge(self, binding: str) -> JobPurgeResponse: ...


def _timestamp(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, tz=UTC)


def _status_from_payload(job_id: str, payload: object) -> JobStatus:
    if not isinstance(payload, dict):
        raise JobApiUnavailableError()
    try:
        if payload.get("jobId") != job_id:
            raise JobApiUnavailableError()
        state_value = payload.get("state")
        if not isinstance(state_value, str):
            raise JobApiUnavailableError()
        error_payload = payload.get("error")
        error: ErrorBody | None = None
        if error_payload is not None:
            if not isinstance(error_payload, dict):
                raise JobApiUnavailableError()
            code = error_payload.get("code")
            message = error_payload.get("message")
            if not isinstance(code, str) or not isinstance(message, str):
                raise JobApiUnavailableError()
            error = ErrorBody(code=code, message=message)
        warnings = payload.get("warnings", [])
        if not isinstance(warnings, list) or any(not isinstance(item, str) for item in warnings):
            raise JobApiUnavailableError()
        expires_at = payload.get("expiresAt")
        return JobStatus(
            job_id=job_id,
            tool=str(payload.get("tool", "")),
            state=JobState(state_value),
            progress=int(payload.get("progress", 0)),
            phase=cast(str | None, payload.get("phase")),
            created_at=_timestamp(int(payload["createdAt"])),
            updated_at=_timestamp(int(payload["updatedAt"])),
            expires_at=_timestamp(int(expires_at)) if expires_at is not None else None,
            error=error,
            warnings=warnings,
        )
    except JobApiUnavailableError:
        raise
    except (KeyError, TypeError, ValueError, ValidationError):
        raise JobApiUnavailableError() from None


def _status_from_record(record: JobRecord) -> JobStatus:
    error = (
        ErrorBody(code=record.error["code"], message=record.error["message"])
        if record.error is not None
        else None
    )
    return JobStatus(
        job_id=record.job_id,
        tool=record.tool,
        state=JobState(record.state),
        progress=record.progress,
        phase=record.phase,
        created_at=_timestamp(record.created_at),
        updated_at=_timestamp(record.updated_at),
        expires_at=_timestamp(record.expires_at),
        error=error,
        warnings=list(record.warnings or []),
    )


def _to_job_result(snapshot: JobSnapshot) -> JobResult:
    if snapshot.status.state is not JobState.SUCCEEDED or snapshot.result_json is None:
        raise JobNotFoundError()
    try:
        result = JobResult.model_validate_json(snapshot.result_json)
    except (ValidationError, ValueError):
        raise JobApiUnavailableError() from None
    if result.job_id != snapshot.status.job_id or result.tool != snapshot.status.tool:
        raise JobApiUnavailableError()
    return result


_LOOKUP_LUA = r"""
local function type_of(key)
  return redis.call('TYPE', key).ok
end
local function is_hex64(value)
  return type(value) == 'string' and #value == 64
    and string.match(value, '^[0-9a-f]+$') ~= nil
end
local function is_job_id(value)
  if type(value) ~= 'string' or #value < 20 or #value > 58
    or string.sub(value, 1, 4) ~= 'job_' then
    return false
  end
  return string.match(string.sub(value, 5), '^[A-Za-z0-9_%-]+$') ~= nil
end
local function is_int(value)
  return type(value) == 'number' and value == math.floor(value)
end
if #KEYS ~= 1 or #ARGV ~= 3 then return {'UNAVAILABLE'} end
local job_key = KEYS[1]
local binding = ARGV[1]
local job_id = ARGV[2]
local include_result = ARGV[3]
if not is_hex64(binding) or not is_job_id(job_id)
  or (include_result ~= '0' and include_result ~= '1')
  or job_key ~= 'job:' .. job_id then
  return {'UNAVAILABLE'}
end
local TOOLS = {
  resume_analyzer = true, jd_analyzer = true, gap_finder = true,
  questionnaire = true, resume_creator = true, cover_letter = true
}
local STATES = {
  queued = true, running = true, succeeded = true, failed = true,
  cancelled = true, expired = true
}
local jt = type_of(job_key)
if jt == 'none' then return {'NOT_FOUND'} end
if jt ~= 'string' then return {'UNAVAILABLE'} end
local raw = redis.call('GET', job_key)
if type(raw) ~= 'string' then return {'UNAVAILABLE'} end
local ok, rec = pcall(cjson.decode, raw)
if not ok or type(rec) ~= 'table' then return {'UNAVAILABLE'} end
if rec.jobId ~= job_id or rec.sessionBinding ~= binding then return {'NOT_FOUND'} end
if rec.schemaVersion ~= '1.0.0' or not TOOLS[rec.tool]
  or type(rec.state) ~= 'string' or not STATES[rec.state] then
  return {'UNAVAILABLE'}
end
if not is_int(rec.progress) or rec.progress < 0 or rec.progress > 100
  or type(rec.phase) ~= 'string'
  or not is_int(rec.createdAt) or rec.createdAt <= 0
  or not is_int(rec.updatedAt) or rec.updatedAt <= 0
  or not is_int(rec.expiresAt) or rec.expiresAt <= 0
  or (rec.cancelRequested ~= nil
    and rec.cancelRequested ~= true and rec.cancelRequested ~= false) then
  return {'UNAVAILABLE'}
end
local out = {
  schemaVersion = '1.0.0', jobId = rec.jobId, tool = rec.tool,
  state = rec.state, progress = rec.progress, phase = rec.phase,
  createdAt = rec.createdAt, updatedAt = rec.updatedAt,
  expiresAt = rec.expiresAt, cancelRequested = rec.cancelRequested == true
}
if rec.terminalAt ~= nil then
  if not is_int(rec.terminalAt) or rec.terminalAt <= 0 then return {'UNAVAILABLE'} end
  out.terminalAt = rec.terminalAt
end
if rec.error ~= nil then
  if type(rec.error) ~= 'table' or type(rec.error.code) ~= 'string'
    or type(rec.error.message) ~= 'string' then
    return {'UNAVAILABLE'}
  end
  out.error = {code = rec.error.code, message = rec.error.message}
end
if rec.warnings ~= nil then
  if type(rec.warnings) ~= 'table' then return {'UNAVAILABLE'} end
  out.warnings = rec.warnings
end
local result_raw = ''
if include_result == '1' then
  local result_key = 'job:result:' .. job_id
  local result_type = type_of(result_key)
  if result_type == 'string' then
    local got = redis.call('GET', result_key)
    if type(got) == 'string' then result_raw = got end
  elseif result_type ~= 'none' then
    return {'UNAVAILABLE'}
  end
end
return {'OK', cjson.encode(out), result_raw}
"""


def _text(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    return None


class RedisJobApiStore:
    """Redis-backed API control-plane operations with in-Redis ownership checks."""

    def __init__(
        self,
        client: Redis,
        *,
        active_cap: int,
        queue_cap: int,
        retry_window: int,
        result_retention: int,
    ) -> None:
        if (
            isinstance(active_cap, bool)
            or not isinstance(active_cap, int)
            or active_cap < 1
            or active_cap > 100
            or isinstance(queue_cap, bool)
            or not isinstance(queue_cap, int)
            or queue_cap < 1
            or queue_cap > 10_000
            or isinstance(retry_window, bool)
            or not isinstance(retry_window, int)
            or retry_window < 1
            or retry_window > 86_400
            or isinstance(result_retention, bool)
            or not isinstance(result_retention, int)
            or result_retention < 1
        ):
            raise ValueError("invalid job configuration")
        self._client = cast(WorkerRedisClient, client)
        self._admission = RedisAdmission(cast(RedisAdmissionClient, client))
        self._worker = RedisWorkerStore(self._client)
        self._active_cap = active_cap
        self._queue_cap = queue_cap
        self._retry_window = retry_window
        self._result_retention = min(result_ttl(result_retention), RESULT_HARD_CAP_SECONDS)

    @classmethod
    def from_url(
        cls,
        url: str,
        *,
        active_cap: int,
        queue_cap: int,
        retry_window: int,
        result_retention: int,
    ) -> RedisJobApiStore:
        return cls(
            Redis.from_url(url),
            active_cap=active_cap,
            queue_cap=queue_cap,
            retry_window=retry_window,
            result_retention=result_retention,
        )

    async def _lookup(
        self, binding: str, job_id: str, *, include_result: bool
    ) -> JobSnapshot | None:
        keys.validate_binding(binding)
        keys.validate_job_id(job_id)
        try:
            raw = await self._client.eval(
                _LOOKUP_LUA,
                1,
                keys.job_key(job_id),
                binding,
                job_id,
                "1" if include_result else "0",
            )
        except Exception:
            raise JobApiUnavailableError() from None
        if not isinstance(raw, (list, tuple)) or not raw:
            raise JobApiUnavailableError()
        tag = _text(raw[0])
        if tag == "NOT_FOUND":
            return None
        if tag != "OK" or len(raw) < 3:
            raise JobApiUnavailableError()
        payload_raw = _text(raw[1])
        result_raw = _text(raw[2])
        if payload_raw is None or result_raw is None:
            raise JobApiUnavailableError()
        try:
            payload = json.loads(payload_raw)
        except ValueError:
            raise JobApiUnavailableError() from None
        status = _status_from_payload(job_id, payload)
        return JobSnapshot(status=status, result_json=result_raw or None)

    async def submit(self, request: JobSubmitRequest) -> JobCreated:
        job_id = f"job_{secrets.token_hex(16)}"
        try:
            admission = AdmissionRequest(
                handle=request.handle,
                binding=request.session_binding,
                digest=request.digest,
                idempotency_key=request.idempotency_key,
                tool=request.tool,
                job_id=job_id,
                active_cap=self._active_cap,
                queue_cap=self._queue_cap,
                window=self._retry_window,
            )
            outcome = await self._admission.admit(admission)
        except AdmissionUnavailable:
            raise JobApiUnavailableError() from None
        except ValueError:
            raise JobInputInvalidError() from None
        if outcome.accepted or outcome.replay:
            if outcome.job_id is None:
                raise JobApiUnavailableError()
            snapshot = await self._lookup(
                request.session_binding, outcome.job_id, include_result=False
            )
            if snapshot is None:
                raise JobApiUnavailableError()
            return JobCreated(
                job_id=snapshot.status.job_id,
                state=snapshot.status.state,
                created_at=snapshot.status.created_at,
            )
        if outcome.code == "E_RATE_LIMITED":
            raise JobRateLimitedError(outcome.retry_after)
        if outcome.code in ("E_INPUT_INVALID", "E_HANDLE_INVALID"):
            raise JobInputInvalidError()
        raise JobApiUnavailableError()

    async def status(self, binding: str, job_id: str) -> JobStatus:
        try:
            snapshot = await self._lookup(binding, job_id, include_result=False)
        except ValueError:
            raise JobNotFoundError() from None
        if snapshot is None:
            raise JobNotFoundError()
        return snapshot.status

    async def result(self, binding: str, job_id: str) -> JobResult:
        try:
            snapshot = await self._lookup(binding, job_id, include_result=True)
        except ValueError:
            raise JobNotFoundError() from None
        if snapshot is None:
            raise JobNotFoundError()
        return _to_job_result(snapshot)

    async def cancel(self, binding: str, job_id: str) -> JobStatus:
        try:
            keys.validate_binding(binding)
            keys.validate_job_id(job_id)
            outcome = await self._worker.request_cancel(
                binding, job_id, result_retention=self._result_retention
            )
        except ValueError:
            raise JobInputInvalidError() from None
        except WorkerUnavailable:
            raise JobApiUnavailableError() from None
        return await self._status_after_cancel(binding, job_id, outcome)

    async def _status_after_cancel(
        self, binding: str, job_id: str, outcome: CancelOutcome
    ) -> JobStatus:
        if outcome.kind == "not_found":
            raise JobNotFoundError()
        if outcome.kind == "unavailable":
            raise JobApiUnavailableError()
        snapshot = await self._lookup(binding, job_id, include_result=False)
        if snapshot is None:
            raise JobNotFoundError()
        return snapshot.status

    async def purge(self, binding: str) -> JobPurgeResponse:
        try:
            keys.validate_binding(binding)
        except ValueError:
            raise JobInputInvalidError() from None
        try:
            result = await self._admission.purge_binding(
                binding,
                max_keys=PURGE_MAX_KEYS,
                max_iterations=PURGE_MAX_ITERATIONS,
            )
        except AdmissionUnavailable:
            raise JobApiUnavailableError() from None
        if result.complete:
            return JobPurgeResponse(status="deleted")
        return JobPurgeResponse(
            status="partial", retry_after=PURGE_RETRY_AFTER_SECONDS
        )


class MemoryJobApiStore:
    """Deterministic offline store for API/workflow tests; mirrors Redis outcomes."""

    def __init__(
        self,
        admission: MemoryAdmission,
        *,
        active_cap: int,
        queue_cap: int,
        retry_window: int,
        result_retention: int,
    ) -> None:
        if (
            isinstance(active_cap, bool)
            or not isinstance(active_cap, int)
            or active_cap < 1
            or active_cap > 100
            or isinstance(queue_cap, bool)
            or not isinstance(queue_cap, int)
            or queue_cap < 1
            or queue_cap > 10_000
            or isinstance(retry_window, bool)
            or not isinstance(retry_window, int)
            or retry_window < 1
            or retry_window > 86_400
            or isinstance(result_retention, bool)
            or not isinstance(result_retention, int)
            or result_retention < 1
        ):
            raise ValueError("invalid job configuration")
        self._admission = admission
        self._active_cap = active_cap
        self._queue_cap = queue_cap
        self._retry_window = retry_window
        self._result_retention = min(result_ttl(result_retention), RESULT_HARD_CAP_SECONDS)

    async def _lookup(
        self, binding: str, job_id: str, *, include_result: bool
    ) -> JobSnapshot | None:
        keys.validate_binding(binding)
        keys.validate_job_id(job_id)
        try:
            record = self._admission.job_record_for_test(job_id)
        except ValueError:
            return None
        if record is None or record.session_binding != binding:
            return None
        result_json = (
            self._admission.result_for_test(job_id) if include_result else None
        )
        return JobSnapshot(
            status=_status_from_record(record),
            result_json=result_json,
        )

    async def submit(self, request: JobSubmitRequest) -> JobCreated:
        job_id = f"job_{secrets.token_hex(16)}"
        try:
            outcome = await self._admission.admit(
                AdmissionRequest(
                    handle=request.handle,
                    binding=request.session_binding,
                    digest=request.digest,
                    idempotency_key=request.idempotency_key,
                    tool=request.tool,
                    job_id=job_id,
                    active_cap=self._active_cap,
                    queue_cap=self._queue_cap,
                    window=self._retry_window,
                )
            )
        except ValueError:
            raise JobInputInvalidError() from None
        if outcome.accepted or outcome.replay:
            if outcome.job_id is None:
                raise JobApiUnavailableError()
            snapshot = await self._lookup(
                request.session_binding, outcome.job_id, include_result=False
            )
            if snapshot is None:
                raise JobApiUnavailableError()
            return JobCreated(
                job_id=snapshot.status.job_id,
                state=snapshot.status.state,
                created_at=snapshot.status.created_at,
            )
        if outcome.code == "E_RATE_LIMITED":
            raise JobRateLimitedError(outcome.retry_after)
        if outcome.code in ("E_INPUT_INVALID", "E_HANDLE_INVALID"):
            raise JobInputInvalidError()
        raise JobApiUnavailableError()

    async def status(self, binding: str, job_id: str) -> JobStatus:
        try:
            snapshot = await self._lookup(binding, job_id, include_result=False)
        except ValueError:
            raise JobNotFoundError() from None
        if snapshot is None:
            raise JobNotFoundError()
        return snapshot.status

    async def result(self, binding: str, job_id: str) -> JobResult:
        try:
            snapshot = await self._lookup(binding, job_id, include_result=True)
        except ValueError:
            raise JobNotFoundError() from None
        if snapshot is None:
            raise JobNotFoundError()
        return _to_job_result(snapshot)

    async def cancel(self, binding: str, job_id: str) -> JobStatus:
        try:
            keys.validate_binding(binding)
            keys.validate_job_id(job_id)
            outcome = await self._admission.request_cancel(
                binding, job_id, result_retention=self._result_retention
            )
        except ValueError:
            raise JobInputInvalidError() from None
        if outcome.kind == "not_found":
            raise JobNotFoundError()
        if outcome.kind == "unavailable":
            raise JobApiUnavailableError()
        snapshot = await self._lookup(binding, job_id, include_result=False)
        if snapshot is None:
            raise JobNotFoundError()
        return snapshot.status

    async def purge(self, binding: str) -> JobPurgeResponse:
        try:
            keys.validate_binding(binding)
        except ValueError:
            raise JobInputInvalidError() from None
        result = await self._admission.purge_binding(
            binding,
            max_keys=PURGE_MAX_KEYS,
            max_iterations=PURGE_MAX_ITERATIONS,
        )
        if result.complete:
            return JobPurgeResponse(status="deleted")
        return JobPurgeResponse(
            status="partial", retry_after=PURGE_RETRY_AFTER_SECONDS
        )


__all__ = [
    "JobApiStore",
    "JobApiUnavailableError",
    "JobInputInvalidError",
    "JobNotFoundError",
    "JobRateLimitedError",
    "JobSnapshot",
    "MemoryJobApiStore",
    "RedisJobApiStore",
]
