"""Redis Streams worker storage boundary and deterministic job record helpers (T-024C).

The worker application never reads job records, raw input, session bindings or
stream payloads from Redis.  It sends only fixed key shapes, bounded arguments,
stream entry IDs and the job ID to private Lua scripts (or Redis stream
commands) and receives only safe outcomes.  Job records live under the existing
approved `job:{jobId}` family; stream records contain only `jobId`.

No new key family or retention period is introduced.  All worker transitions
use the approved TTL helpers, release active capacity and delete raw input
atomically with terminal state, keep the session job index for purge, and
record failed jobs in the approved dead stream with its 24-hour TTL.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol, cast

from redis.asyncio import Redis

from schemas.jobs import TOOL_ALLOWLIST
from storage import keys
from storage.ttl import RESULT_HARD_CAP_SECONDS

STREAM_KEY = "stream:jobs"
CONSUMER_GROUP = "ai-workers"
QUEUE_KEY = "queue:jobs"
DEAD_STREAM_KEY = "stream:jobs:dead"
MAX_DELIVERY_ATTEMPTS = 2
STREAM_CLEANUP_MAX_ENTRIES = 500
DEFAULT_CONSUMER = "worker-1"
DEFAULT_LEASE_SECONDS = 30
DEFAULT_DEADLINE_SECONDS = 240
WORKER_CONCURRENCY = 1

TERMINAL_STATES = frozenset({"succeeded", "failed", "cancelled", "expired"})
JOB_STATES = frozenset({"queued", "running", *TERMINAL_STATES})
TERMINAL_ERRORS: dict[str, str] = {
    "E_CANCELLED": "Cancelled.",
    "E_INTERNAL": "Something went wrong.",
    "E_TIMEOUT": "The request took too long.",
    "E_INPUT_INVALID": "Check the highlighted fields.",
    "E_INFERENCE_UNAVAILABLE": "The AI service is busy. Try again.",
}
TERMINAL_PHASES = {
    "succeeded": "completed",
    "failed": "failed",
    "cancelled": "cancelled",
    "expired": "expired",
}

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_JOB_ID_RE = re.compile(r"^job_[A-Za-z0-9_-]{16,54}$")
_TOKEN_RE = re.compile(r"^[0-9a-f]{16,64}$")
_PHASE_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_CONSUMER_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_STREAM_ID_RE = re.compile(r"^\d+-\d+$")
_STREAM_CLEANUP_CURSOR_RE = re.compile(r"^\(\d+-\d+$")
_START_ID = "0-0"
_CLEANUP_HEAD = "-"

LUA_JOB_SCHEMA_VERSION = "1.0.0"
LUA_MAX_ENTRY_BYTES = 65_536


class WorkerUnavailable(Exception):
    """Safe worker storage failure; never carries driver text, keys or identifiers."""

    def __init__(self) -> None:
        super().__init__("Worker storage is temporarily unavailable.")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_consumer(value: str) -> str:
    if not isinstance(value, str) or _CONSUMER_RE.fullmatch(value) is None:
        raise ValueError("invalid consumer")
    return value


def validate_claim_token(value: str) -> str:
    if not isinstance(value, str) or _TOKEN_RE.fullmatch(value) is None:
        raise ValueError("invalid claim token")
    return value


def validate_phase(value: str) -> str:
    if not isinstance(value, str) or _PHASE_RE.fullmatch(value) is None:
        raise ValueError("invalid phase")
    return value


def validate_stream_entry_id(value: str) -> str:
    if not isinstance(value, str) or _STREAM_ID_RE.fullmatch(value) is None:
        raise ValueError("invalid stream entry")
    return value


def validate_result_json(job_id: str, tool: str, result_json: str) -> str:
    """Validate a serialized JobResult before it crosses the Redis boundary."""
    if not isinstance(result_json, str) or len(result_json.encode("utf-8")) > LUA_MAX_ENTRY_BYTES:
        raise ValueError("invalid result")
    try:
        payload = json.loads(result_json)
    except ValueError:
        raise ValueError("invalid result") from None
    if not isinstance(payload, dict):
        raise ValueError("invalid result")
    if payload.get("schemaVersion") != LUA_JOB_SCHEMA_VERSION:
        raise ValueError("invalid result")
    if payload.get("jobId") != job_id or payload.get("tool") != tool:
        raise ValueError("invalid result")
    if not isinstance(payload.get("result"), dict):
        raise ValueError("invalid result")
    warnings = payload.get("warnings")
    if not isinstance(warnings, list) or any(not isinstance(item, str) for item in warnings):
        raise ValueError("invalid result")
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        raise ValueError("invalid result")
    return result_json


@dataclass
class JobRecord:
    """Internal ephemeral job envelope persisted at `job:{jobId}`.

    Timestamps are Unix seconds so `storage.sweeper` (T-011A) can read
    `terminalAt` without changing its contract.  The T-024 API maps this
    internal envelope to the public `JobStatus` contract.
    """

    job_id: str
    session_binding: str
    tool: str
    state: str
    progress: int
    phase: str
    created_at: int
    updated_at: int
    expires_at: int
    terminal_at: int | None = None
    lease_until: int | None = None
    claim_token: str | None = None
    cancel_requested: bool = False
    error: dict[str, str] | None = None
    warnings: list[str] | None = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schemaVersion": LUA_JOB_SCHEMA_VERSION,
            "jobId": self.job_id,
            "sessionBinding": self.session_binding,
            "tool": self.tool,
            "state": self.state,
            "progress": self.progress,
            "phase": self.phase,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
            "expiresAt": self.expires_at,
            "cancelRequested": self.cancel_requested,
        }
        if self.terminal_at is not None:
            payload["terminalAt"] = self.terminal_at
        if self.lease_until is not None:
            payload["leaseUntil"] = self.lease_until
        if self.claim_token is not None:
            payload["claimToken"] = self.claim_token
        if self.error is not None:
            payload["error"] = dict(self.error)
        if self.warnings:
            payload["warnings"] = list(self.warnings)
        return payload

    def to_json(self) -> str:
        return json.dumps(self.to_payload(), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_payload(cls, payload: object) -> JobRecord:
        if not isinstance(payload, dict):
            raise ValueError("invalid job record")
        if payload.get("schemaVersion") != LUA_JOB_SCHEMA_VERSION:
            raise ValueError("invalid job record")
        job_id = payload.get("jobId")
        binding = payload.get("sessionBinding")
        tool = payload.get("tool")
        state = payload.get("state")
        progress = payload.get("progress")
        phase = payload.get("phase")
        created_at = payload.get("createdAt")
        updated_at = payload.get("updatedAt")
        expires_at = payload.get("expiresAt")
        cancel_requested = payload.get("cancelRequested")
        if (
            not isinstance(job_id, str)
            or _JOB_ID_RE.fullmatch(job_id) is None
            or not isinstance(binding, str)
            or _HEX64_RE.fullmatch(binding) is None
            or not isinstance(tool, str)
            or tool not in TOOL_ALLOWLIST
            or not isinstance(state, str)
            or state not in JOB_STATES
            or not _is_int(progress)
            or not 0 <= cast(int, progress) <= 100
            or not isinstance(phase, str)
            or _PHASE_RE.fullmatch(phase) is None
            or not _is_int(created_at)
            or not _is_int(updated_at)
            or not _is_int(expires_at)
            or cast(int, created_at) <= 0
            or cast(int, updated_at) <= 0
            or cast(int, expires_at) <= 0
            or not isinstance(cancel_requested, bool)
        ):
            raise ValueError("invalid job record")
        terminal_at = payload.get("terminalAt")
        lease_until = payload.get("leaseUntil")
        claim_token = payload.get("claimToken")
        if terminal_at is not None and (not _is_int(terminal_at) or cast(int, terminal_at) <= 0):
            raise ValueError("invalid job record")
        if lease_until is not None and (not _is_int(lease_until) or cast(int, lease_until) <= 0):
            raise ValueError("invalid job record")
        if claim_token is not None and (
            not isinstance(claim_token, str) or _TOKEN_RE.fullmatch(claim_token) is None
        ):
            raise ValueError("invalid job record")
        error = payload.get("error")
        if error is not None and (
            not isinstance(error, dict)
            or not isinstance(error.get("code"), str)
            or error.get("code") not in TERMINAL_ERRORS
            or not isinstance(error.get("message"), str)
        ):
            raise ValueError("invalid job record")
        warnings = payload.get("warnings")
        if warnings is not None and (
            not isinstance(warnings, list) or any(not isinstance(item, str) for item in warnings)
        ):
            raise ValueError("invalid job record")
        return cls(
            job_id=job_id,
            session_binding=binding,
            tool=tool,
            state=state,
            progress=cast(int, progress),
            phase=phase,
            created_at=cast(int, created_at),
            updated_at=cast(int, updated_at),
            expires_at=cast(int, expires_at),
            terminal_at=cast(int | None, terminal_at),
            lease_until=cast(int | None, lease_until),
            claim_token=claim_token,
            cancel_requested=cancel_requested,
            error=cast(dict[str, str] | None, error),
            warnings=cast(list[str] | None, warnings),
        )

    @classmethod
    def from_json(cls, raw: str | None) -> JobRecord | None:
        if raw is None:
            return None
        try:
            payload = json.loads(raw)
        except ValueError:
            raise ValueError("invalid job record") from None
        return cls.from_payload(payload)


@dataclass(frozen=True)
class ClaimedJob:
    job_id: str
    tool: str
    cancel_requested: bool = False


@dataclass(frozen=True)
class ClaimOutcome:
    kind: str
    claimed: ClaimedJob | None = None
    terminal_state: str | None = None


@dataclass(frozen=True)
class ProgressOutcome:
    kind: str
    cancel_requested: bool = False


@dataclass(frozen=True)
class TerminalOutcome:
    kind: str
    state: str | None = None


@dataclass(frozen=True)
class CancelOutcome:
    kind: str
    state: str | None = None


@dataclass(frozen=True)
class StreamDelivery:
    entry_id: str
    job_id: str | None
    delivery_count: int
    reclaimed: bool


@dataclass(frozen=True)
class StreamCleanupResult:
    deleted: int
    examined: int
    complete: bool


class WorkerStore(Protocol):
    """Operations the single worker needs from the verified storage boundary."""

    async def ensure_group(self) -> None: ...

    async def read_new(
        self, consumer: str, *, block_ms: int = 0
    ) -> StreamDelivery | None: ...

    async def auto_claim(
        self, consumer: str, *, min_idle_ms: int
    ) -> StreamDelivery | None: ...

    async def claim(
        self,
        job_id: str,
        *,
        claim_token: str,
        lease_seconds: int,
        delivery_count: int,
        reclaimed: bool,
        result_retention: int,
    ) -> ClaimOutcome: ...

    async def record_progress(
        self,
        job_id: str,
        *,
        claim_token: str,
        progress: int,
        phase: str,
        lease_seconds: int,
    ) -> ProgressOutcome: ...

    async def request_cancel(
        self, binding: str, job_id: str, *, result_retention: int
    ) -> CancelOutcome: ...

    async def commit_terminal(
        self,
        job_id: str,
        *,
        claim_token: str,
        state: str,
        error_code: str | None,
        result_json: str | None,
        result_retention: int,
    ) -> TerminalOutcome: ...

    async def ack(self, entry_id: str) -> bool: ...

    async def cleanup_stream(self, *, max_entries: int) -> StreamCleanupResult: ...


class WorkerRedisClient(Protocol):
    async def eval(self, script: str, numkeys: int, *keys_and_args: str) -> Any: ...

    async def execute_command(self, *args: str | int) -> Any: ...

    async def xpending_range(
        self,
        name: str,
        groupname: str,
        min: str,
        max: str,
        count: int,
    ) -> Any: ...


_COMMON_LUA = r"""
local TOOLS = {
  resume_analyzer = true, jd_analyzer = true, gap_finder = true,
  questionnaire = true, resume_creator = true, cover_letter = true
}
local STATES = {
  queued = true, running = true, succeeded = true, failed = true,
  cancelled = true, expired = true
}
local TERMINAL = {
  succeeded = true, failed = true, cancelled = true, expired = true
}
local PHASES = {
  succeeded = 'completed', failed = 'failed',
  cancelled = 'cancelled', expired = 'expired'
}
local ERRORS = {
  E_CANCELLED = 'Cancelled.',
  E_INTERNAL = 'Something went wrong.',
  E_TIMEOUT = 'The request took too long.',
  E_INPUT_INVALID = 'Check the highlighted fields.',
  E_INFERENCE_UNAVAILABLE = 'The AI service is busy. Try again.'
}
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
local function is_uint_arg(raw, min_v, max_v)
  if type(raw) ~= 'string' or #raw < 1 or #raw > 12
    or string.match(raw, '^%d+$') == nil then
    return nil
  end
  local value = tonumber(raw)
  if not value or value < min_v or value > max_v or value ~= math.floor(value) then
    return nil
  end
  return value
end
local function is_token(value)
  return type(value) == 'string' and #value >= 16 and #value <= 64
    and string.match(value, '^[0-9a-f]+$') ~= nil
end
local function is_phase(value)
  return type(value) == 'string' and #value >= 1 and #value <= 32
    and string.match(value, '^[a-z][a-z0-9_]*$') ~= nil
end
local function now_seconds()
  local t = redis.call('TIME')
  local n = tonumber(t[1])
  if not n or n <= 0 or n ~= math.floor(n) then return nil end
  return n
end
local function valid_record(rec, job_id)
  if type(rec) ~= 'table' then return false end
  if rec.schemaVersion ~= '1.0.0' or rec.jobId ~= job_id then return false end
  if not is_hex64(rec.sessionBinding) or not TOOLS[rec.tool] then return false end
  if type(rec.state) ~= 'string' or not STATES[rec.state] then return false end
  if not is_int(rec.progress) or rec.progress < 0 or rec.progress > 100 then return false end
  if not is_phase(rec.phase) then return false end
  if not is_int(rec.createdAt) or rec.createdAt <= 0 then return false end
  if not is_int(rec.updatedAt) or rec.updatedAt <= 0 then return false end
  if not is_int(rec.expiresAt) or rec.expiresAt <= 0 then return false end
  if rec.cancelRequested ~= true and rec.cancelRequested ~= false then return false end
  if rec.terminalAt ~= nil
    and (not is_int(rec.terminalAt) or rec.terminalAt <= 0) then return false end
  if rec.leaseUntil ~= nil
    and (not is_int(rec.leaseUntil) or rec.leaseUntil <= 0) then return false end
  if rec.claimToken ~= nil and not is_token(rec.claimToken) then return false end
  if rec.error ~= nil then
    if type(rec.error) ~= 'table' or type(rec.error.code) ~= 'string'
      or ERRORS[rec.error.code] == nil or type(rec.error.message) ~= 'string' then
      return false
    end
  end
  if rec.warnings ~= nil and type(rec.warnings) ~= 'table' then return false end
  return true
end
local function load_record(job_key, job_id)
  local kind = type_of(job_key)
  if kind == 'none' then return 'missing', nil end
  if kind ~= 'string' then return 'invalid', nil end
  local raw = redis.call('GET', job_key)
  if type(raw) ~= 'string' then return 'invalid', nil end
  local ok, rec = pcall(cjson.decode, raw)
  if not ok or not valid_record(rec, job_id) then return 'invalid', nil end
  return 'ok', rec
end
local function clear_lease(rec)
  rec.leaseUntil = nil
  rec.claimToken = nil
end
local function release_capacity(active_key, active_type, queue_key, queue_type, job_id)
  if active_type == 'set' then
    redis.call('SREM', active_key, job_id)
    if redis.call('SCARD', active_key) == 0 then redis.call('DEL', active_key) end
  end
  if queue_type == 'list' then
    redis.call('LREM', queue_key, 0, job_id)
    if redis.call('LLEN', queue_key) == 0 then redis.call('DEL', queue_key) end
  end
end
local function fail_exhausted(rec, job_key, job_id, queue_key, queue_type,
    active_key, active_type, result_key, result_type, dead_key, dead_type,
    now, ttl, retention)
  if active_type ~= 'none' and active_type ~= 'set' then return {'UNAVAILABLE'} end
  if queue_type ~= 'none' and queue_type ~= 'list' then return {'UNAVAILABLE'} end
  if result_type ~= 'none' and result_type ~= 'string' then return {'UNAVAILABLE'} end
  if dead_type ~= 'none' and dead_type ~= 'stream' then return {'UNAVAILABLE'} end
  release_capacity(active_key, active_type, queue_key, queue_type, job_id)
  redis.call('DEL', 'job:input:' .. job_id)
  if result_type == 'string' then redis.call('DEL', result_key) end
  rec.state = 'failed'
  rec.phase = 'failed'
  rec.updatedAt = now
  rec.terminalAt = now
  rec.expiresAt = now + ttl
  rec.error = {code = 'E_INTERNAL', message = ERRORS['E_INTERNAL']}
  clear_lease(rec)
  redis.call('SET', job_key, cjson.encode(rec), 'EX', ttl)
  redis.call('XADD', dead_key, '*', 'jobId', job_id)
  redis.call('EXPIRE', dead_key, 86400)
  return {'FAILED_EXHAUSTED'}
end
"""

_CLAIM_LUA = (
    _COMMON_LUA
    + r"""
if #KEYS ~= 3 or #ARGV ~= 7 then return {'UNAVAILABLE'} end
local job_key = KEYS[1]
local queue_key = KEYS[2]
local dead_key = KEYS[3]
local job_id = ARGV[1]
local token = ARGV[2]
local lease_seconds = is_uint_arg(ARGV[3], 1, 600)
local delivery_count = is_uint_arg(ARGV[4], 1, 1000000)
local reclaimed = ARGV[5]
local retention = is_uint_arg(ARGV[6], 1, 1800)
local max_delivery = is_uint_arg(ARGV[7], 1, 10)
if not is_job_id(job_id) or not is_token(token)
  or not lease_seconds or not delivery_count
  or (reclaimed ~= '0' and reclaimed ~= '1')
  or not retention or not max_delivery
  or queue_key ~= 'queue:jobs' or dead_key ~= 'stream:jobs:dead'
  or job_key ~= 'job:' .. job_id then
  return {'UNAVAILABLE'}
end
local now = now_seconds()
if not now then return {'UNAVAILABLE'} end
local status, rec = load_record(job_key, job_id)
if status == 'missing' then return {'GONE'} end
if status ~= 'ok' then return {'UNAVAILABLE'} end
if TERMINAL[rec.state] then return {'TERMINAL', rec.state} end
if now >= rec.expiresAt then return {'GONE'} end
if rec.state ~= 'queued' then
  if rec.state ~= 'running' then return {'UNAVAILABLE'} end
  if reclaimed ~= '1' then return {'NOT_ELIGIBLE'} end
  if rec.leaseUntil ~= nil and now <= rec.leaseUntil then return {'NOT_ELIGIBLE'} end
end
local active_key = 'active:' .. rec.sessionBinding
local active_type = type_of(active_key)
local queue_type = type_of(queue_key)
if active_type ~= 'none' and active_type ~= 'set' then return {'UNAVAILABLE'} end
if queue_type ~= 'none' and queue_type ~= 'list' then return {'UNAVAILABLE'} end
if delivery_count > max_delivery then
  local result_key = 'job:result:' .. job_id
  local result_type = type_of(result_key)
  local dead_type = type_of(dead_key)
  local ttl = retention
  return fail_exhausted(rec, job_key, job_id, queue_key, queue_type,
    active_key, active_type, result_key, result_type, dead_key, dead_type,
    now, ttl, retention)
end
rec.state = 'running'
if rec.progress < 5 then rec.progress = 5 end
rec.phase = 'running'
rec.updatedAt = now
rec.leaseUntil = now + lease_seconds
rec.claimToken = token
rec.terminalAt = nil
rec.error = nil
redis.call('SET', job_key, cjson.encode(rec), 'KEEPTTL')
if queue_type == 'list' then
  redis.call('LREM', queue_key, 0, job_id)
  if redis.call('LLEN', queue_key) == 0 then redis.call('DEL', queue_key) end
end
local cancel = '0'
if rec.cancelRequested then cancel = '1' end
return {'CLAIMED', rec.tool, cancel}
"""
)

_PROGRESS_LUA = (
    _COMMON_LUA
    + r"""
if #KEYS ~= 1 or #ARGV ~= 5 then return {'UNAVAILABLE'} end
local job_key = KEYS[1]
local job_id = ARGV[1]
local token = ARGV[2]
local progress = is_uint_arg(ARGV[3], 0, 100)
local phase = ARGV[4]
local lease_seconds = is_uint_arg(ARGV[5], 1, 600)
if not is_job_id(job_id) or not is_token(token) or progress == nil
  or not is_phase(phase) or not lease_seconds
  or job_key ~= 'job:' .. job_id then
  return {'UNAVAILABLE'}
end
local now = now_seconds()
if not now then return {'UNAVAILABLE'} end
local status, rec = load_record(job_key, job_id)
if status == 'missing' then return {'GONE'} end
if status ~= 'ok' then return {'UNAVAILABLE'} end
if TERMINAL[rec.state] then return {'TERMINAL'} end
if rec.state ~= 'running' or rec.claimToken ~= token then return {'STALE'} end
if rec.leaseUntil == nil or now >= rec.leaseUntil then return {'LEASE_EXPIRED'} end
if progress > rec.progress then rec.progress = progress end
rec.phase = phase
rec.updatedAt = now
rec.leaseUntil = now + lease_seconds
redis.call('SET', job_key, cjson.encode(rec), 'KEEPTTL')
local cancel = '0'
if rec.cancelRequested then cancel = '1' end
return {'OK', cancel}
"""
)

_CANCEL_LUA = (
    _COMMON_LUA
    + r"""
if #KEYS ~= 2 or #ARGV ~= 3 then return {'UNAVAILABLE'} end
local job_key = KEYS[1]
local queue_key = KEYS[2]
local binding = ARGV[1]
local job_id = ARGV[2]
local retention = is_uint_arg(ARGV[3], 1, 1800)
if not is_hex64(binding) or not is_job_id(job_id) or not retention
  or queue_key ~= 'queue:jobs' or job_key ~= 'job:' .. job_id then
  return {'UNAVAILABLE'}
end
local now = now_seconds()
if not now then return {'UNAVAILABLE'} end
local status, rec = load_record(job_key, job_id)
if status == 'missing' then return {'NOT_FOUND'} end
if status ~= 'ok' then return {'UNAVAILABLE'} end
if rec.sessionBinding ~= binding then return {'NOT_FOUND'} end
if TERMINAL[rec.state] then return {'TERMINAL', rec.state} end
if now >= rec.expiresAt then return {'NOT_FOUND'} end
if rec.state == 'running' then
  rec.cancelRequested = true
  rec.updatedAt = now
  rec.phase = 'cancelling'
  redis.call('SET', job_key, cjson.encode(rec), 'KEEPTTL')
  return {'CANCEL_REQUESTED'}
end
if rec.state ~= 'queued' then return {'UNAVAILABLE'} end
local active_key = 'active:' .. binding
local active_type = type_of(active_key)
local queue_type = type_of(queue_key)
local result_key = 'job:result:' .. job_id
local result_type = type_of(result_key)
if active_type ~= 'none' and active_type ~= 'set' then return {'UNAVAILABLE'} end
if queue_type ~= 'none' and queue_type ~= 'list' then return {'UNAVAILABLE'} end
if result_type ~= 'none' and result_type ~= 'string' then return {'UNAVAILABLE'} end
rec.state = 'cancelled'
rec.phase = 'cancelled'
rec.updatedAt = now
rec.terminalAt = now
rec.expiresAt = now + retention
rec.cancelRequested = true
rec.error = {code = 'E_CANCELLED', message = ERRORS['E_CANCELLED']}
clear_lease(rec)
redis.call('SET', job_key, cjson.encode(rec), 'EX', retention)
if result_type == 'string' then redis.call('DEL', result_key) end
redis.call('DEL', 'job:input:' .. job_id)
release_capacity(active_key, active_type, queue_key, queue_type, job_id)
return {'CANCELLED'}
"""
)

_TERMINAL_LUA = (
    _COMMON_LUA
    + r"""
if #KEYS ~= 3 or #ARGV ~= 6 then return {'UNAVAILABLE'} end
local job_key = KEYS[1]
local queue_key = KEYS[2]
local dead_key = KEYS[3]
local job_id = ARGV[1]
local token = ARGV[2]
local state = ARGV[3]
local error_code = ARGV[4]
local result_json = ARGV[5]
local retention = is_uint_arg(ARGV[6], 1, 1800)
if not is_job_id(job_id) or not is_token(token) or not TERMINAL[state]
  or not retention or queue_key ~= 'queue:jobs' or dead_key ~= 'stream:jobs:dead'
  or job_key ~= 'job:' .. job_id then
  return {'UNAVAILABLE'}
end
local decoded_result = nil
if state == 'succeeded' then
  if result_json == '' or #result_json > 65536 then return {'UNAVAILABLE'} end
  local ok_result, result = pcall(cjson.decode, result_json)
  if not ok_result or type(result) ~= 'table' or result.jobId ~= job_id
    or TOOLS[result.tool] == nil or result.schemaVersion ~= '1.0.0' then
    return {'UNAVAILABLE'}
  end
  decoded_result = result
else
  if ERRORS[error_code] == nil then return {'UNAVAILABLE'} end
end
local now = now_seconds()
if not now then return {'UNAVAILABLE'} end
local status, rec = load_record(job_key, job_id)
if status == 'missing' then return {'GONE'} end
if status ~= 'ok' then return {'UNAVAILABLE'} end
if TERMINAL[rec.state] then return {'ALREADY_TERMINAL', rec.state} end
if rec.state ~= 'running' then return {'NOT_READY'} end
if rec.claimToken ~= token then return {'STALE'} end
if state == 'succeeded' and decoded_result.tool ~= rec.tool then return {'UNAVAILABLE'} end
local active_key = 'active:' .. rec.sessionBinding
local active_type = type_of(active_key)
local queue_type = type_of(queue_key)
local result_key = 'job:result:' .. job_id
local result_type = type_of(result_key)
local dead_type = type_of(dead_key)
if active_type ~= 'none' and active_type ~= 'set' then return {'UNAVAILABLE'} end
if queue_type ~= 'none' and queue_type ~= 'list' then return {'UNAVAILABLE'} end
if result_type ~= 'none' and result_type ~= 'string' then return {'UNAVAILABLE'} end
if state == 'succeeded' and result_type ~= 'none' then return {'UNAVAILABLE'} end
if state == 'failed' and dead_type ~= 'none' and dead_type ~= 'stream' then
  return {'UNAVAILABLE'}
end
local ttl = retention
release_capacity(active_key, active_type, queue_key, queue_type, job_id)
redis.call('DEL', 'job:input:' .. job_id)
if state == 'succeeded' then
  redis.call('SET', result_key, result_json, 'EX', ttl)
else
  if result_type == 'string' then redis.call('DEL', result_key) end
end
rec.state = state
rec.phase = PHASES[state]
if state == 'succeeded' then rec.progress = 100 end
rec.updatedAt = now
rec.terminalAt = now
rec.expiresAt = now + ttl
rec.cancelRequested = (state == 'cancelled')
clear_lease(rec)
if state == 'succeeded' then
  rec.error = nil
else
  rec.error = {code = error_code, message = ERRORS[error_code]}
end
redis.call('SET', job_key, cjson.encode(rec), 'EX', ttl)
if state == 'failed' then
  redis.call('XADD', dead_key, '*', 'jobId', job_id)
  redis.call('EXPIRE', dead_key, 86400)
end
return {'OK', state}
"""
)

_CLEANUP_LUA = (
    _COMMON_LUA
    + r"""
if #KEYS ~= 1 or #ARGV ~= 3 then return {'UNAVAILABLE'} end
local stream_key = KEYS[1]
local max_entries = is_uint_arg(ARGV[1], 1, 500)
local group = ARGV[2]
local start_cursor = ARGV[3]
if stream_key ~= 'stream:jobs' or group ~= 'ai-workers' or not max_entries
  or type(start_cursor) ~= 'string' then
  return {'UNAVAILABLE'}
end
if start_cursor ~= '-' then
  if string.sub(start_cursor, 1, 1) ~= '('
    or string.match(string.sub(start_cursor, 2), '^%d+-%d+$') == nil then
    return {'UNAVAILABLE'}
  end
end
local stream_type = type_of(stream_key)
if stream_type == 'none' then return {0, 0, 1, '-'} end
if stream_type ~= 'stream' then return {'UNAVAILABLE'} end
local cursor = start_cursor
local next_cursor = '-'
local examined = 0
local deleted = 0
local complete = false
while examined < max_entries do
  local batch = max_entries - examined
  if batch > 100 then batch = 100 end
  local entries = redis.call('XRANGE', stream_key, cursor, '+', 'COUNT', batch)
  if #entries == 0 then
    complete = true
    next_cursor = '-'
    break
  end
  local last_id = entries[#entries][1]
  for i = 1, #entries do
    examined = examined + 1
    local entry_id = entries[i][1]
    local fields = entries[i][2]
    local job_id = nil
    if type(fields) == 'table' and #fields == 2 and fields[1] == 'jobId'
      and type(fields[2]) == 'string' then
      job_id = fields[2]
    end
    local eligible = false
    if job_id == nil or not is_job_id(job_id) then
      eligible = true
    else
      local jk = 'job:' .. job_id
      local jt = type_of(jk)
      if jt == 'none' then
        eligible = true
      elseif jt == 'string' then
        local raw = redis.call('GET', jk)
        local ok, rec = pcall(cjson.decode, raw)
        if ok and type(rec) == 'table' and rec.state ~= nil
          and TERMINAL[rec.state] == true then
          eligible = true
        end
      end
    end
    if eligible then
      pcall(redis.call, 'XACK', stream_key, group, entry_id)
      local removed = redis.call('XDEL', stream_key, entry_id)
      if removed and removed > 0 then deleted = deleted + 1 end
    end
  end
  if #entries < batch then
    complete = true
    next_cursor = '-'
    break
  end
  cursor = '(' .. last_id
  next_cursor = cursor
end
return {deleted, examined, complete and 1 or 0, next_cursor}
"""
)


def _text(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    return None


def _int_reply(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = _text(value)
    if text is None or not text.isdigit():
        return None
    return int(text)


def _list_reply(raw: object) -> list[object]:
    if not isinstance(raw, (list, tuple)):
        raise WorkerUnavailable()
    return list(raw)


def _tag(raw: object) -> tuple[list[str], Any]:
    items = _list_reply(raw)
    if not items:
        raise WorkerUnavailable()
    tag = _text(items[0])
    if tag is None:
        raise WorkerUnavailable()
    return [tag, *[str(_text(item) or "") for item in items[1:]]], items


def _extract_job_id(fields: object) -> str | None:
    if not isinstance(fields, dict):
        return None
    decoded: dict[str, str | None] = {}
    for key, value in fields.items():
        name = _text(key)
        if name is None:
            return None
        decoded[name] = _text(value)
    if set(decoded) != {"jobId"}:
        return None
    candidate = decoded["jobId"]
    if candidate is None or _JOB_ID_RE.fullmatch(candidate) is None:
        return None
    return candidate


class RedisWorkerStore:
    """Private Redis implementation of worker transitions and stream cleanup."""

    def __init__(self, client: WorkerRedisClient) -> None:
        self._client = client
        self._owns_client = False
        self._cleanup_cursor = _CLEANUP_HEAD
        self._reclaim_cursor = _START_ID

    @classmethod
    def from_url(cls, url: str) -> RedisWorkerStore:
        store = cls(cast(WorkerRedisClient, Redis.from_url(url)))
        store._owns_client = True
        return store

    async def close(self) -> None:
        if self._owns_client:
            client = cast(Redis, self._client)
            self._owns_client = False
            try:
                await client.aclose()
            except Exception:
                return

    async def ensure_group(self) -> None:
        try:
            await self._client.execute_command(
                "XGROUP", "CREATE", STREAM_KEY, CONSUMER_GROUP, "0", "MKSTREAM"
            )
        except Exception as exc:
            if "BUSYGROUP" in str(exc):
                return
            raise WorkerUnavailable() from None

    async def _read_reply(self, consumer: str, block_ms: int) -> object:
        args: list[str | int] = [
            "XREADGROUP",
            "GROUP",
            CONSUMER_GROUP,
            consumer,
            "COUNT",
            1,
        ]
        if block_ms > 0:
            args.extend(["BLOCK", block_ms])
        args.extend(["STREAMS", STREAM_KEY, ">"])
        try:
            return await self._client.execute_command(*args)
        except Exception:
            raise WorkerUnavailable() from None

    async def read_new(
        self, consumer: str, *, block_ms: int = 0
    ) -> StreamDelivery | None:
        validate_consumer(consumer)
        if not _is_int(block_ms) or block_ms < 0 or block_ms > 60_000:
            raise ValueError("invalid wait bound")
        raw = await self._read_reply(consumer, block_ms)
        if raw is None:
            return None
        try:
            rows = _list_reply(raw)
            if not rows:
                return None
            stream_row = _list_reply(rows[0])
            if len(stream_row) < 2:
                raise WorkerUnavailable()
            entries = _list_reply(stream_row[1])
            if not entries:
                return None
            entry = _list_reply(entries[0])
            if len(entry) < 2:
                raise WorkerUnavailable()
            entry_id = _text(entry[0])
            if entry_id is None or _STREAM_ID_RE.fullmatch(entry_id) is None:
                raise WorkerUnavailable()
            fields: object = entry[1]
            return StreamDelivery(entry_id, _extract_job_id(fields), 1, False)
        except WorkerUnavailable:
            raise
        except Exception:
            raise WorkerUnavailable() from None

    async def auto_claim(
        self, consumer: str, *, min_idle_ms: int
    ) -> StreamDelivery | None:
        validate_consumer(consumer)
        if not _is_int(min_idle_ms) or min_idle_ms < 0 or min_idle_ms > 3_600_000:
            raise ValueError("invalid idle bound")
        try:
            raw = await self._client.execute_command(
                "XAUTOCLAIM",
                STREAM_KEY,
                CONSUMER_GROUP,
                consumer,
                str(min_idle_ms),
                self._reclaim_cursor,
                "COUNT",
                1,
            )
            rows = _list_reply(raw)
            if len(rows) < 2:
                raise WorkerUnavailable()
            next_cursor = _text(rows[0])
            if next_cursor is None or _STREAM_ID_RE.fullmatch(next_cursor) is None:
                raise WorkerUnavailable()
            messages = _list_reply(rows[1])
            if not messages:
                self._reclaim_cursor = next_cursor
                return None
            entry = _list_reply(messages[0])
            if len(entry) < 2:
                raise WorkerUnavailable()
            entry_id = _text(entry[0])
            if entry_id is None or _STREAM_ID_RE.fullmatch(entry_id) is None:
                raise WorkerUnavailable()
            fields: object = entry[1]
            pending = await self._client.xpending_range(
                STREAM_KEY, CONSUMER_GROUP, entry_id, entry_id, 1
            )
            pending_rows = _list_reply(pending)
            delivery_count = 1
            if pending_rows:
                pending_entry = pending_rows[0]
                parsed: int | None = None
                if isinstance(pending_entry, dict):
                    for key, value in pending_entry.items():
                        if _text(key) == "times_delivered":
                            parsed = _int_reply(value)
                            break
                else:
                    row = _list_reply(pending_entry)
                    if len(row) >= 4:
                        parsed = _int_reply(row[3])
                if parsed is None or parsed < 1:
                    raise WorkerUnavailable()
                delivery_count = parsed
            delivery = StreamDelivery(
                entry_id, _extract_job_id(fields), delivery_count, True
            )
            self._reclaim_cursor = next_cursor
            return delivery
        except WorkerUnavailable:
            raise
        except ValueError:
            raise
        except Exception:
            raise WorkerUnavailable() from None

    async def claim(
        self,
        job_id: str,
        *,
        claim_token: str,
        lease_seconds: int,
        delivery_count: int,
        reclaimed: bool,
        result_retention: int,
    ) -> ClaimOutcome:
        keys.validate_job_id(job_id)
        validate_claim_token(claim_token)
        if (
            not _is_int(lease_seconds)
            or lease_seconds < 1
            or lease_seconds > 600
            or not _is_int(delivery_count)
            or delivery_count < 1
            or delivery_count > 1_000_000
            or not _is_int(result_retention)
            or result_retention < 1
            or result_retention > RESULT_HARD_CAP_SECONDS
        ):
            raise ValueError("invalid claim arguments")
        script_keys = [keys.job_key(job_id), QUEUE_KEY, DEAD_STREAM_KEY]
        arguments = [
            job_id,
            claim_token,
            str(lease_seconds),
            str(delivery_count),
            "1" if reclaimed else "0",
            str(result_retention),
            str(MAX_DELIVERY_ATTEMPTS),
        ]
        try:
            raw = await self._client.eval(
                _CLAIM_LUA, len(script_keys), *script_keys, *arguments
            )
        except Exception:
            raise WorkerUnavailable() from None
        try:
            values, _ = _tag(raw)
            tag = values[0]
            if tag == "CLAIMED" and len(values) >= 3:
                tool = values[1]
                if tool not in TOOL_ALLOWLIST:
                    raise WorkerUnavailable()
                return ClaimOutcome(
                    "claimed",
                    claimed=ClaimedJob(
                        job_id=job_id,
                        tool=tool,
                        cancel_requested=values[2] == "1",
                    ),
                )
            if tag == "TERMINAL" and len(values) >= 2 and values[1] in TERMINAL_STATES:
                return ClaimOutcome("terminal", terminal_state=values[1])
            if tag == "GONE":
                return ClaimOutcome("gone")
            if tag == "NOT_ELIGIBLE":
                return ClaimOutcome("not_eligible")
            if tag == "FAILED_EXHAUSTED":
                return ClaimOutcome("failed_exhausted", terminal_state="failed")
            if tag == "UNAVAILABLE":
                return ClaimOutcome("unavailable")
            raise WorkerUnavailable()
        except WorkerUnavailable:
            raise
        except Exception:
            raise WorkerUnavailable() from None

    async def record_progress(
        self,
        job_id: str,
        *,
        claim_token: str,
        progress: int,
        phase: str,
        lease_seconds: int,
    ) -> ProgressOutcome:
        keys.validate_job_id(job_id)
        validate_claim_token(claim_token)
        validate_phase(phase)
        if (
            not _is_int(progress)
            or progress < 0
            or progress > 100
            or not _is_int(lease_seconds)
            or lease_seconds < 1
            or lease_seconds > 600
        ):
            raise ValueError("invalid progress arguments")
        script_keys = [keys.job_key(job_id)]
        arguments = [
            job_id,
            claim_token,
            str(progress),
            phase,
            str(lease_seconds),
        ]
        try:
            raw = await self._client.eval(
                _PROGRESS_LUA, len(script_keys), *script_keys, *arguments
            )
        except Exception:
            raise WorkerUnavailable() from None
        values, _ = _tag(raw)
        tag = values[0]
        if tag == "OK" and len(values) >= 2:
            return ProgressOutcome("ok", cancel_requested=values[1] == "1")
        if tag == "TERMINAL":
            return ProgressOutcome("terminal")
        if tag == "GONE":
            return ProgressOutcome("gone")
        if tag == "STALE":
            return ProgressOutcome("stale")
        if tag == "LEASE_EXPIRED":
            return ProgressOutcome("lease_expired")
        if tag == "UNAVAILABLE":
            return ProgressOutcome("unavailable")
        raise WorkerUnavailable()

    async def request_cancel(
        self, binding: str, job_id: str, *, result_retention: int
    ) -> CancelOutcome:
        keys.validate_binding(binding)
        keys.validate_job_id(job_id)
        if (
            not _is_int(result_retention)
            or result_retention < 1
            or result_retention > RESULT_HARD_CAP_SECONDS
        ):
            raise ValueError("invalid retention")
        script_keys = [keys.job_key(job_id), QUEUE_KEY]
        arguments = [binding, job_id, str(result_retention)]
        try:
            raw = await self._client.eval(
                _CANCEL_LUA, len(script_keys), *script_keys, *arguments
            )
        except Exception:
            raise WorkerUnavailable() from None
        values, _ = _tag(raw)
        tag = values[0]
        if tag == "CANCELLED":
            return CancelOutcome("cancelled", state="cancelled")
        if tag == "CANCEL_REQUESTED":
            return CancelOutcome("cancel_requested", state="running")
        if tag == "TERMINAL" and len(values) >= 2 and values[1] in TERMINAL_STATES:
            return CancelOutcome("terminal", state=values[1])
        if tag == "NOT_FOUND":
            return CancelOutcome("not_found")
        if tag == "UNAVAILABLE":
            return CancelOutcome("unavailable")
        raise WorkerUnavailable()

    async def commit_terminal(
        self,
        job_id: str,
        *,
        claim_token: str,
        state: str,
        error_code: str | None,
        result_json: str | None,
        result_retention: int,
    ) -> TerminalOutcome:
        keys.validate_job_id(job_id)
        validate_claim_token(claim_token)
        if state not in TERMINAL_STATES:
            raise ValueError("invalid terminal state")
        if (
            not _is_int(result_retention)
            or result_retention < 1
            or result_retention > RESULT_HARD_CAP_SECONDS
        ):
            raise ValueError("invalid retention")
        if state == "succeeded":
            if result_json is None:
                raise ValueError("invalid result")
        else:
            if error_code is None or error_code not in TERMINAL_ERRORS:
                raise ValueError("invalid error code")
            result_json = ""
        script_keys = [keys.job_key(job_id), QUEUE_KEY, DEAD_STREAM_KEY]
        arguments = [
            job_id,
            claim_token,
            state,
            error_code or "",
            result_json or "",
            str(result_retention),
        ]
        try:
            raw = await self._client.eval(
                _TERMINAL_LUA, len(script_keys), *script_keys, *arguments
            )
        except Exception:
            raise WorkerUnavailable() from None
        values, _ = _tag(raw)
        tag = values[0]
        if tag == "OK" and len(values) >= 2 and values[1] in TERMINAL_STATES:
            return TerminalOutcome("ok", state=values[1])
        if tag == "ALREADY_TERMINAL" and len(values) >= 2 and values[1] in TERMINAL_STATES:
            return TerminalOutcome("already_terminal", state=values[1])
        if tag == "GONE":
            return TerminalOutcome("gone")
        if tag == "STALE":
            return TerminalOutcome("stale")
        if tag == "LEASE_EXPIRED":
            return TerminalOutcome("lease_expired")
        if tag == "NOT_READY":
            return TerminalOutcome("not_ready")
        if tag == "UNAVAILABLE":
            return TerminalOutcome("unavailable")
        raise WorkerUnavailable()

    async def ack(self, entry_id: str) -> bool:
        validate_stream_entry_id(entry_id)
        try:
            raw = await self._client.execute_command(
                "XACK", STREAM_KEY, CONSUMER_GROUP, entry_id
            )
        except Exception:
            raise WorkerUnavailable() from None
        value = _int_reply(raw)
        if value is None or value < 0:
            raise WorkerUnavailable()
        return value > 0

    async def cleanup_stream(self, *, max_entries: int) -> StreamCleanupResult:
        if not _is_int(max_entries) or max_entries < 1 or max_entries > STREAM_CLEANUP_MAX_ENTRIES:
            raise ValueError("invalid cleanup bound")
        try:
            raw = await self._client.eval(
                _CLEANUP_LUA,
                1,
                STREAM_KEY,
                str(max_entries),
                CONSUMER_GROUP,
                self._cleanup_cursor,
            )
        except Exception:
            raise WorkerUnavailable() from None
        try:
            items = _list_reply(raw)
            if len(items) == 1 and _text(items[0]) == "UNAVAILABLE":
                raise WorkerUnavailable()
            if len(items) != 4:
                raise WorkerUnavailable()
            deleted = _int_reply(items[0])
            examined = _int_reply(items[1])
            complete = _int_reply(items[2])
            next_cursor = _text(items[3])
            if (
                deleted is None
                or examined is None
                or complete not in (0, 1)
                or deleted < 0
                or examined < 0
                or deleted > examined
                or next_cursor is None
                or (
                    next_cursor != _CLEANUP_HEAD
                    and _STREAM_CLEANUP_CURSOR_RE.fullmatch(next_cursor) is None
                )
            ):
                raise WorkerUnavailable()
            self._cleanup_cursor = next_cursor
            return StreamCleanupResult(
                deleted=deleted, examined=examined, complete=complete == 1
            )
        except WorkerUnavailable:
            raise
        except Exception:
            raise WorkerUnavailable() from None

