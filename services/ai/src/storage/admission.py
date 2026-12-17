"""Single atomic job admission (D-046, T-024B1).

The AI application never reads or parses admission descriptors or rate-limit
rule keys: the descriptor is decoded, validated and converted into counter
operations entirely inside the private Redis Lua script. The application
receives only a safe outcome (codes, replay flag, at most the job ID). Every
check and key type/value validation happens before the first write in Lua,
including the stream append target. Rejections and failed scripts leave
handles, counters, job/idempotency records, capacity and stream untouched.
Handles, digests, bindings, buckets and keys never appear in errors, logs or
metrics.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, cast

from redis.asyncio import Redis

from schemas.jobs import TOOL_ALLOWLIST
from storage import keys
from storage.purge import PurgeResult
from storage.ttl import (
    DEAD_STREAM_TTL_SECONDS,
    IDEMPOTENCY_TTL_SECONDS,
    PURGE_MAX_ITERATIONS,
    PURGE_MAX_KEYS,
    RESULT_HARD_CAP_SECONDS,
    SESSION_JOBS_TTL_SECONDS,
    require_positive_ttl,
    result_ttl,
)
from storage.worker import (
    MAX_DELIVERY_ATTEMPTS,
    STREAM_CLEANUP_MAX_ENTRIES,
    TERMINAL_ERRORS,
    TERMINAL_STATES,
    CancelOutcome,
    ClaimedJob,
    ClaimOutcome,
    JobRecord,
    ProgressOutcome,
    StreamCleanupResult,
    StreamDelivery,
    TerminalOutcome,
    WorkerUnavailable,
    validate_claim_token,
    validate_consumer,
    validate_phase,
    validate_result_json,
    validate_stream_entry_id,
)

STREAM_KEY = "stream:jobs"
QUEUE_KEY = "queue:jobs"
STAGING_INDEX_PREFIX = "admit:idx:"
GLOBAL_BUCKET = "0" * 64
JOB_TTL_SECONDS = RESULT_HARD_CAP_SECONDS
ACTIVE_QUEUE_TTL_SECONDS = RESULT_HARD_CAP_SECONDS
MAX_ACTIVE_CAP = 100
MAX_QUEUE_CAP = 10_000
MAX_WINDOW_SECONDS = 86_400
MAX_RETRY_HINT = 60
MAX_RULE_LIMIT = 1_000_000_000
MAX_ACTIVE_SCAN = 2_048
MAX_QUEUE_SCAN = 20_000
HANDLE_RE = re.compile(r"^hdl_[0-9a-f]{64}$")
IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
JOB_ID_RE = re.compile(r"^job_[A-Za-z0-9_-]{16,54}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
REJECT_CODES = frozenset(
    {"E_HANDLE_INVALID", "E_INPUT_INVALID", "E_RATE_LIMITED", "E_UNAVAILABLE"}
)
RULE_SCOPES = ("session-daily", "ip-daily", "global-daily")
RULE_KEY_RE = re.compile(r"^rl:([^:]+):([^:]+):([^:]+)$")

# The Lua scripts mirror these constants; keep them in sync. The only dynamic
# rule keys live inside the admission script and are derived from the staged
# descriptor there, never returned to Python.
_ADMISSION_LUA = r"""
local TOOLS = {
  resume_analyzer = true, jd_analyzer = true, gap_finder = true,
  questionnaire = true, resume_creator = true, cover_letter = true
}
local SCOPES = {'session-daily', 'ip-daily', 'global-daily'}
local GLOBAL_BUCKET = string.rep('0', 64)
local JOB_TTL = 1800
local CAPACITY_TTL = 1800
local IDEM_TTL = 600
local SESSION_TTL = 86400
local MAX_ACTIVE = 2048
local MAX_QUEUE = 20000

local function reject(code)
  return {'REJECT', code}
end

local function reject_limited(hint)
  return {'REJECT', 'E_RATE_LIMITED', tostring(hint)}
end

local function type_of(key)
  local reply = redis.call('TYPE', key)
  return reply.ok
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

local function is_idem(value)
  if type(value) ~= 'string' or #value < 8 or #value > 128 then
    return false
  end
  return string.match(value, '^[A-Za-z0-9_%-]+$') ~= nil
end

local function is_handle(value)
  return type(value) == 'string' and #value == 68
    and string.sub(value, 1, 4) == 'hdl_'
    and string.match(string.sub(value, 5), '^[0-9a-f]+$') ~= nil
end

local function is_descriptor_key(value)
  return type(value) == 'string' and #value == 74
    and string.sub(value, 1, 10) == 'admit:hdl_'
    and string.match(string.sub(value, 11), '^[0-9a-f]+$') ~= nil
end

local function parse_counter(raw)
  if type(raw) ~= 'string' or #raw < 1 or #raw > 18 then return nil end
  if string.match(raw, '^%d+$') == nil then return nil end
  if #raw > 1 and string.sub(raw, 1, 1) == '0' then return nil end
  local value = tonumber(raw)
  if not value or value < 0 or value ~= math.floor(value) then return nil end
  return value
end

local function parse_uint(raw, min_value, max_value)
  if type(raw) ~= 'string' or #raw < 1 or #raw > 12
    or string.match(raw, '^%d+$') == nil then
    return nil
  end
  local value = tonumber(raw)
  if not value or value < min_value or value > max_value
    or value ~= math.floor(value) then
    return nil
  end
  return value
end

-- Bounded argument and key validation before any state access.
if #KEYS ~= 8 or #ARGV ~= 8 then return reject('E_UNAVAILABLE') end
local binding = ARGV[1]
local digest = ARGV[2]
local idem_key_arg = ARGV[3]
local tool = ARGV[4]
local job_id = ARGV[5]
local active_cap = parse_uint(ARGV[6], 1, 100)
local queue_cap = parse_uint(ARGV[7], 1, 10000)
local window = parse_uint(ARGV[8], 1, 86400)

if not is_hex64(binding) or not is_hex64(digest) or not is_idem(idem_key_arg)
  or type(tool) ~= 'string' or not TOOLS[tool] or not is_job_id(job_id)
  or not active_cap or not queue_cap or not window then
  return reject('E_UNAVAILABLE')
end

local descriptor_key = KEYS[1]
local index_key = KEYS[2]
local idem_key = KEYS[3]
local active_key = KEYS[4]
local queue_key = KEYS[5]
local job_key = KEYS[6]
local session_jobs_key = KEYS[7]
local stream_key = KEYS[8]

if not is_descriptor_key(descriptor_key)
  or index_key ~= 'admit:idx:' .. binding
  or #idem_key ~= 134
  or string.sub(idem_key, 1, 70) ~= 'idem:' .. binding .. ':'
  or string.match(string.sub(idem_key, 71), '^[0-9a-f]+$') == nil
  or active_key ~= 'active:' .. binding
  or queue_key ~= 'queue:jobs'
  or job_key ~= 'job:' .. job_id
  or session_jobs_key ~= 'session_jobs:' .. binding
  or stream_key ~= 'stream:jobs' then
  return reject('E_UNAVAILABLE')
end

local time_reply = redis.call('TIME')
local now = tonumber(time_reply[1])
if not now or now <= 0 or now ~= math.floor(now) then
  return reject('E_UNAVAILABLE')
end

-- Idempotency is checked first so an exact replay works after the handle was
-- consumed or a response was lost. Changed request identity is rejected.
local idem_type = type_of(idem_key)
if idem_type ~= 'none' then
  if idem_type ~= 'string' then return reject('E_UNAVAILABLE') end
  local raw_idem = redis.call('GET', idem_key)
  if type(raw_idem) ~= 'string' then return reject('E_UNAVAILABLE') end
  local ok_decode, stored = pcall(cjson.decode, raw_idem)
  if not ok_decode or type(stored) ~= 'table' then
    return reject('E_UNAVAILABLE')
  end
  if type(stored.binding) ~= 'string' or type(stored.digest) ~= 'string'
    or type(stored.idempotencyKey) ~= 'string'
    or type(stored.tool) ~= 'string' or not is_job_id(stored.jobId) then
    return reject('E_UNAVAILABLE')
  end
  if stored.binding ~= binding or stored.digest ~= digest
    or stored.idempotencyKey ~= idem_key_arg or stored.tool ~= tool then
    return reject('E_INPUT_INVALID')
  end
  local original_job_key = 'job:' .. stored.jobId
  local original_type = type_of(original_job_key)
  if original_type == 'none' then return reject('E_HANDLE_INVALID') end
  if original_type ~= 'string' then return reject('E_UNAVAILABLE') end
  return {'REPLAY', stored.jobId}
end

-- Descriptor and rule validation happens entirely inside Redis.
local descriptor_type = type_of(descriptor_key)
if descriptor_type == 'none' then return reject('E_HANDLE_INVALID') end
if descriptor_type ~= 'string' then return reject('E_UNAVAILABLE') end
local raw_descriptor = redis.call('GET', descriptor_key)
if type(raw_descriptor) ~= 'string' then return reject('E_UNAVAILABLE') end
local ok_desc, descriptor = pcall(cjson.decode, raw_descriptor)
if not ok_desc or type(descriptor) ~= 'table' then
  return reject('E_UNAVAILABLE')
end
if type(descriptor.binding) ~= 'string' or type(descriptor.digest) ~= 'string'
  or type(descriptor.idempotencyKey) ~= 'string'
  or type(descriptor.tool) ~= 'string' then
  return reject('E_UNAVAILABLE')
end
if descriptor.binding ~= binding or descriptor.digest ~= digest
  or descriptor.idempotencyKey ~= idem_key_arg
  or descriptor.tool ~= tool then
  return reject('E_HANDLE_INVALID')
end

local window_start = descriptor.windowStart
local window_end = descriptor.windowEnd
if type(window_start) ~= 'number' or type(window_end) ~= 'number'
  or window_start < 0 or window_end < 0
  or window_start ~= math.floor(window_start)
  or window_end ~= math.floor(window_end)
  or window_start % 86400 ~= 0
  or window_end ~= window_start + 86400 then
  return reject('E_UNAVAILABLE')
end
if now >= window_end or now < window_start then
  return reject('E_HANDLE_INVALID')
end

local rules = descriptor.rules
if type(rules) ~= 'table' or #rules ~= 3 then
  return reject('E_UNAVAILABLE')
end
local rule_keys = {}
local rule_limits = {}
for i = 1, 3 do
  local rule = rules[i]
  if type(rule) ~= 'table' then return reject('E_UNAVAILABLE') end
  local key = rule.key
  local limit = rule.limit
  if type(key) ~= 'string' or type(limit) ~= 'number'
    or limit < 1 or limit > 1000000000 or limit ~= math.floor(limit) then
    return reject('E_UNAVAILABLE')
  end
  local scope, bucket, win = string.match(key, '^rl:([^:]+):([^:]+):([^:]+)$')
  if not scope or scope ~= SCOPES[i] or not is_hex64(bucket)
    or not win or string.match(win, '^%d+$') == nil
    or tonumber(win) ~= window_start then
    return reject('E_UNAVAILABLE')
  end
  if i == 1 and bucket ~= binding then return reject('E_UNAVAILABLE') end
  if i == 3 and bucket ~= GLOBAL_BUCKET then return reject('E_UNAVAILABLE') end
  if key ~= 'rl:' .. scope .. ':' .. bucket .. ':' .. win then
    return reject('E_UNAVAILABLE')
  end
  rule_keys[i] = key
  rule_limits[i] = limit
end

local index_type = type_of(index_key)
if index_type == 'none' then return reject('E_HANDLE_INVALID') end
if index_type ~= 'set' then return reject('E_UNAVAILABLE') end
if redis.call('SISMEMBER', index_key, descriptor_key) == 0 then
  return reject('E_HANDLE_INVALID')
end

-- Validate all counter values before any decision or write.
local counter_values = {}
for i = 1, 3 do
  local counter_type = type_of(rule_keys[i])
  if counter_type == 'none' then
    counter_values[i] = 0
  elseif counter_type ~= 'string' then
    return reject('E_UNAVAILABLE')
  else
    local raw_counter = redis.call('GET', rule_keys[i])
    if raw_counter == false or raw_counter == nil then
      counter_values[i] = 0
    else
      local parsed = parse_counter(raw_counter)
      if parsed == nil then return reject('E_UNAVAILABLE') end
      counter_values[i] = parsed
    end
  end
end

local existing_job_type = type_of(job_key)
if existing_job_type ~= 'none' then
  if existing_job_type ~= 'string' then return reject('E_UNAVAILABLE') end
  return reject('E_INPUT_INVALID')
end

-- Validate active-set membership and live capacity.
local active_type = type_of(active_key)
if active_type ~= 'none' and active_type ~= 'set' then
  return reject('E_UNAVAILABLE')
end
local live_active = 0
local stale_active = {}
if active_type == 'set' then
  if redis.call('SCARD', active_key) > MAX_ACTIVE then
    return reject('E_UNAVAILABLE')
  end
  local active_seen = {}
  local cursor = '0'
  local iterations = 0
  repeat
    local scan = redis.call('SSCAN', active_key, cursor, 'COUNT', 100)
    cursor = tostring(scan[1])
    local members = scan[2]
    for j = 1, #members do
      local member = members[j]
      if not is_job_id(member) then return reject('E_UNAVAILABLE') end
      if not active_seen[member] then
        active_seen[member] = true
        local member_key = 'job:' .. member
        local member_type = type_of(member_key)
        if member_type == 'none' then
          stale_active[#stale_active + 1] = member
        elseif member_type == 'string' then
          live_active = live_active + 1
        else
          return reject('E_UNAVAILABLE')
        end
      end
    end
    iterations = iterations + 1
    if cursor ~= '0' and iterations >= 50 then
      return reject('E_UNAVAILABLE')
    end
  until cursor == '0'
end

-- Validate queue membership and live queue depth.
local queue_type = type_of(queue_key)
if queue_type ~= 'none' and queue_type ~= 'list' then
  return reject('E_UNAVAILABLE')
end
local live_queue = 0
local stale_queue = {}
if queue_type == 'list' then
  local total = redis.call('LLEN', queue_key)
  if total > MAX_QUEUE then return reject('E_UNAVAILABLE') end
  local stale_seen = {}
  local offset = 0
  local chunk = 200
  while offset < total do
    local items = redis.call('LRANGE', queue_key, offset, offset + chunk - 1)
    if #items == 0 then break end
    for j = 1, #items do
      local member = items[j]
      if not is_job_id(member) then return reject('E_UNAVAILABLE') end
      local member_key = 'job:' .. member
      local member_type = type_of(member_key)
      if member_type == 'none' then
        if not stale_seen[member] then
          stale_seen[member] = true
          stale_queue[#stale_queue + 1] = member
        end
      elseif member_type == 'string' then
        live_queue = live_queue + 1
      else
        return reject('E_UNAVAILABLE')
      end
    end
    offset = offset + chunk
  end
end

local session_type = type_of(session_jobs_key)
if session_type ~= 'none' and session_type ~= 'set' then
  return reject('E_UNAVAILABLE')
end
local stream_type = type_of(stream_key)
if stream_type ~= 'none' and stream_type ~= 'stream' then
  return reject('E_UNAVAILABLE')
end

-- All touched state has been validated. Now apply bounded capacity decisions.
local hint = math.max(1, math.min(60, window))
if live_active >= active_cap then return reject_limited(hint) end
if live_queue >= queue_cap then return reject_limited(hint) end
for i = 1, 3 do
  if counter_values[i] >= rule_limits[i] then return reject_limited(hint) end
end

-- Commit: every precondition above is established before the first write.
redis.call('DEL', descriptor_key)
redis.call('SREM', index_key, descriptor_key)
if redis.call('SCARD', index_key) == 0 then redis.call('DEL', index_key) end
for j = 1, #stale_active do
  redis.call('SREM', active_key, stale_active[j])
end
for j = 1, #stale_queue do
  redis.call('LREM', queue_key, 0, stale_queue[j])
end
for i = 1, 3 do
  redis.call('INCR', rule_keys[i])
  redis.call('EXPIREAT', rule_keys[i], window_end)
end
redis.call('SADD', active_key, job_id)
redis.call('EXPIRE', active_key, CAPACITY_TTL)
redis.call('LPUSH', queue_key, job_id)
redis.call('EXPIRE', queue_key, CAPACITY_TTL)
local job_payload = cjson.encode({
  schemaVersion = '1.0.0', jobId = job_id, sessionBinding = binding,
  tool = tool, state = 'queued', progress = 0, phase = 'queued',
  createdAt = now, updatedAt = now, expiresAt = now + JOB_TTL,
  cancelRequested = false
})
redis.call('SET', job_key, job_payload, 'EX', JOB_TTL)
redis.call('SADD', session_jobs_key, job_id)
redis.call('EXPIRE', session_jobs_key, SESSION_TTL)
local identity = cjson.encode({
  binding = binding, digest = digest, idempotencyKey = idem_key_arg,
  jobId = job_id, tool = tool
})
redis.call('SET', idem_key, identity, 'EX', IDEM_TTL)
redis.call('XADD', stream_key, '*', 'jobId', job_id)
return {'ACCEPTED', job_id}
"""

_RELEASE_LUA = r"""
local active_key = KEYS[1]
local queue_key = KEYS[2]
local job_id = ARGV[1]
local binding = ARGV[2]
if #KEYS ~= 2 or #ARGV ~= 2 then return {'UNAVAILABLE'} end
if type(binding) ~= 'string' or #binding ~= 64
  or string.match(binding, '^[0-9a-f]+$') == nil
  or active_key ~= 'active:' .. binding then
  return {'UNAVAILABLE'}
end
if type(job_id) ~= 'string' or #job_id < 20 or #job_id > 58
  or string.sub(job_id, 1, 4) ~= 'job_'
  or string.match(string.sub(job_id, 5), '^[A-Za-z0-9_%-]+$') == nil
  or queue_key ~= 'queue:jobs' then
  return {'UNAVAILABLE'}
end
local active_type = redis.call('TYPE', active_key).ok
if active_type ~= 'none' and active_type ~= 'set' then return {'UNAVAILABLE'} end
local queue_type = redis.call('TYPE', queue_key).ok
if queue_type ~= 'none' and queue_type ~= 'list' then return {'UNAVAILABLE'} end
if active_type == 'set' then
  redis.call('SREM', active_key, job_id)
  if redis.call('SCARD', active_key) == 0 then redis.call('DEL', active_key) end
end
if queue_type == 'list' then
  redis.call('LREM', queue_key, 0, job_id)
  if redis.call('LLEN', queue_key) == 0 then redis.call('DEL', queue_key) end
end
return {'OK'}
"""

_STATE_LUA = r"""
local counters = 0
local active = 0
local jobs = 0
local cursor = '0'
local iterations = 0
repeat
  local scan = redis.call('SCAN', cursor, 'COUNT', 500)
  cursor = tostring(scan[1])
  local found = scan[2]
  for i = 1, #found do
    local key = found[i]
    if string.sub(key, 1, 3) == 'rl:' then
      local kind = redis.call('TYPE', key).ok
      if kind == 'string' then
        local raw = redis.call('GET', key)
        local value = tonumber(raw)
        if value and value == math.floor(value) then counters = counters + value end
      end
    elseif string.sub(key, 1, 7) == 'active:' then
      local kind = redis.call('TYPE', key).ok
      if kind == 'set' then active = active + redis.call('SCARD', key) end
    elseif string.sub(key, 1, 4) == 'job:' then
      if string.sub(key, 1, 10) ~= 'job:input:'
        and string.sub(key, 1, 11) ~= 'job:result:' then
        jobs = jobs + 1
      end
    end
  end
  iterations = iterations + 1
until cursor == '0' or iterations >= 100
local queue = 0
if redis.call('TYPE', 'queue:jobs').ok == 'list' then
  queue = redis.call('LLEN', 'queue:jobs')
end
local stream = 0
if redis.call('TYPE', 'stream:jobs').ok == 'stream' then
  stream = redis.call('XLEN', 'stream:jobs')
end
return {counters, active, queue, jobs, stream}
"""

_PURGE_LUA = r"""
local index_key = KEYS[1]
local session_jobs_key = KEYS[2]
local active_key = KEYS[3]
local queue_key = KEYS[4]
local binding = ARGV[1]
local max_keys = tonumber(ARGV[2])
local max_iterations = tonumber(ARGV[3])

local function unavailable()
  return {'UNAVAILABLE'}
end

if #KEYS ~= 4 or #ARGV ~= 3 then return unavailable() end
if type(binding) ~= 'string' or #binding ~= 64
  or string.match(binding, '^[0-9a-f]+$') == nil then
  return unavailable()
end
if not max_keys or max_keys ~= math.floor(max_keys)
  or max_keys < 1 or max_keys > 500 then
  return unavailable()
end
if not max_iterations or max_iterations ~= math.floor(max_iterations)
  or max_iterations < 1 or max_iterations > 50 then
  return unavailable()
end
if index_key ~= 'admit:idx:' .. binding
  or session_jobs_key ~= 'session_jobs:' .. binding
  or active_key ~= 'active:' .. binding
  or queue_key ~= 'queue:jobs' then
  return unavailable()
end

local function type_of(key)
  return redis.call('TYPE', key).ok
end

-- Validate all target key types before the first write.
local index_type = type_of(index_key)
local session_type = type_of(session_jobs_key)
local active_type = type_of(active_key)
local queue_type = type_of(queue_key)
if (index_type ~= 'none' and index_type ~= 'set')
  or (session_type ~= 'none' and session_type ~= 'set')
  or (active_type ~= 'none' and active_type ~= 'set')
  or (queue_type ~= 'none' and queue_type ~= 'list') then
  return unavailable()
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

local budget = max_keys
local iterations_left = max_iterations
local deleted = 0
local incomplete = false

local function remove_job_candidate(job_id)
  deleted = deleted + redis.call('DEL', 'job:' .. job_id)
  deleted = deleted + redis.call('DEL', 'job:input:' .. job_id)
  deleted = deleted + redis.call('DEL', 'job:result:' .. job_id)
  if queue_type == 'list' then redis.call('LREM', queue_key, 0, job_id) end
  if session_type == 'set' then redis.call('SREM', session_jobs_key, job_id) end
  if active_type == 'set' then redis.call('SREM', active_key, job_id) end
end

-- 1. Bounded drain of staged descriptors for this binding.
if index_type == 'set' then
  local cursor = '0'
  while true do
    if budget <= 0 or iterations_left <= 0 then break end
    local scan = redis.call('SSCAN', index_key, cursor, 'COUNT', 100)
    iterations_left = iterations_left - 1
    cursor = tostring(scan[1])
    local members = scan[2]
    for i = 1, #members do
      if budget <= 0 then break end
      local member = members[i]
      budget = budget - 1
      if type(member) == 'string' and #member == 74
        and string.sub(member, 1, 10) == 'admit:hdl_'
        and string.match(string.sub(member, 11), '^[0-9a-f]+$') ~= nil then
        deleted = deleted + redis.call('DEL', member)
      end
      redis.call('SREM', index_key, member)
    end
    if cursor == '0' then break end
  end
  if redis.call('SCARD', index_key) == 0 then
    redis.call('DEL', index_key)
  else
    incomplete = true
  end
end

-- 2. Bounded drain of this binding's session job index.
if session_type == 'set' then
  local cursor = '0'
  while true do
    if budget <= 0 or iterations_left <= 0 then break end
    local scan = redis.call('SSCAN', session_jobs_key, cursor, 'COUNT', 100)
    iterations_left = iterations_left - 1
    cursor = tostring(scan[1])
    local members = scan[2]
    for i = 1, #members do
      if budget <= 0 then break end
      local member = members[i]
      budget = budget - 1
      if is_job_id(member) then
        remove_job_candidate(member)
      else
        redis.call('SREM', session_jobs_key, member)
      end
    end
    if cursor == '0' then break end
  end
  if redis.call('SCARD', session_jobs_key) == 0 then
    redis.call('DEL', session_jobs_key)
  else
    incomplete = true
  end
end

-- 3. Bounded drain of active members (also removes stale/orphan members).
if active_type == 'set' then
  local cursor = '0'
  while true do
    if budget <= 0 or iterations_left <= 0 then break end
    local scan = redis.call('SSCAN', active_key, cursor, 'COUNT', 100)
    iterations_left = iterations_left - 1
    cursor = tostring(scan[1])
    local members = scan[2]
    for i = 1, #members do
      if budget <= 0 then break end
      local member = members[i]
      budget = budget - 1
      if is_job_id(member) then
        remove_job_candidate(member)
      else
        redis.call('SREM', active_key, member)
      end
    end
    if cursor == '0' then break end
  end
  if redis.call('SCARD', active_key) == 0 then
    redis.call('DEL', active_key)
  else
    incomplete = true
  end
end

-- 4. Bounded SCAN of idempotency records for this binding.
local idem_prefix = 'idem:' .. binding .. ':'
local idem_pattern = idem_prefix .. '*'
local cursor = '0'
local idem_scan_done = false
while true do
  if iterations_left <= 0 then break end
  local scan = redis.call('SCAN', cursor, 'MATCH', idem_pattern, 'COUNT', 100)
  iterations_left = iterations_left - 1
  cursor = tostring(scan[1])
  local found = scan[2]
  local stopped = false
  for i = 1, #found do
    local key = found[i]
    if #key == #idem_prefix + 64 and string.sub(key, 1, #idem_prefix) == idem_prefix
      and is_hex64(string.sub(key, #idem_prefix + 1)) then
      if budget <= 0 then
        stopped = true
        break
      end
      budget = budget - 1
      deleted = deleted + redis.call('DEL', key)
    end
  end
  if stopped then break end
  if cursor == '0' then
    idem_scan_done = true
    break
  end
end
if not idem_scan_done then incomplete = true end

-- Remove the global queue key only when it has drained completely.
if queue_type == 'list' and redis.call('LLEN', queue_key) == 0 then
  redis.call('DEL', queue_key)
end

return {deleted, incomplete and 0 or 1}
"""


@dataclass(frozen=True)
class AdmissionRequest:
    handle: str
    binding: str
    digest: str
    idempotency_key: str
    tool: str
    job_id: str
    active_cap: int
    queue_cap: int
    window: int

    def validated(self) -> AdmissionRequest:
        keys.validate_binding(self.binding)
        keys.validate_hash(self.digest)
        keys.validate_job_id(self.job_id)
        if not isinstance(self.handle, str) or HANDLE_RE.fullmatch(self.handle) is None:
            raise ValueError("invalid handle")
        if (
            not isinstance(self.idempotency_key, str)
            or IDEMPOTENCY_RE.fullmatch(self.idempotency_key) is None
        ):
            raise ValueError("invalid idempotency key")
        if not isinstance(self.tool, str) or self.tool not in TOOL_ALLOWLIST:
            raise ValueError("invalid tool")
        if (
            isinstance(self.active_cap, bool)
            or not isinstance(self.active_cap, int)
            or self.active_cap < 1
            or self.active_cap > MAX_ACTIVE_CAP
        ):
            raise ValueError("invalid active cap")
        if (
            isinstance(self.queue_cap, bool)
            or not isinstance(self.queue_cap, int)
            or self.queue_cap < 1
            or self.queue_cap > MAX_QUEUE_CAP
        ):
            raise ValueError("invalid queue cap")
        if (
            isinstance(self.window, bool)
            or not isinstance(self.window, int)
            or self.window < 1
            or self.window > MAX_WINDOW_SECONDS
        ):
            raise ValueError("invalid retry window")
        return self


@dataclass(frozen=True)
class AdmissionResult:
    accepted: bool
    replay: bool = False
    code: str | None = None
    retry_after: int = 1
    job_id: str | None = None


class AdmissionUnavailable(Exception):
    """Safe storage failure; never carries driver text, keys or identifiers."""

    def __init__(self) -> None:
        super().__init__("Admission storage is temporarily unavailable.")


class RedisAdmissionClient(Protocol):
    """Minimal boundary for the private admission scripts."""

    async def eval(
        self, script: str, numkeys: int, *keys_and_args: str
    ) -> Any: ...


class AdmissionStore(Protocol):
    async def admit(self, request: AdmissionRequest) -> AdmissionResult: ...

    async def state(self) -> dict[str, int]: ...

    async def release_capacity(self, binding: str, job_id: str) -> None: ...

    async def purge_binding(
        self,
        binding: str,
        *,
        max_keys: int = PURGE_MAX_KEYS,
        max_iterations: int = PURGE_MAX_ITERATIONS,
    ) -> PurgeResult: ...


def _require_handle(handle: str) -> str:
    if not isinstance(handle, str) or HANDLE_RE.fullmatch(handle) is None:
        raise ValueError("invalid handle")
    return handle


def descriptor_key(handle: str) -> str:
    return f"admit:{_require_handle(handle)}"


def idempotency_hash(binding: str, idempotency: str) -> str:
    """Architecture §7.5 index: HMAC-SHA256(session binding, client key)."""
    keys.validate_binding(binding)
    if not isinstance(idempotency, str) or IDEMPOTENCY_RE.fullmatch(idempotency) is None:
        raise ValueError("invalid idempotency key")
    return hmac.new(
        binding.encode("ascii"), idempotency.encode("ascii"), hashlib.sha256
    ).hexdigest()


def idem_key(binding: str, idempotency: str) -> str:
    return keys.idempotency_key(binding, idempotency_hash(binding, idempotency))


def active_key(binding: str) -> str:
    keys.validate_binding(binding)
    return f"active:{binding}"


def index_key(binding: str) -> str:
    keys.validate_binding(binding)
    return f"{STAGING_INDEX_PREFIX}{binding}"


def job_key(job_id: str) -> str:
    return keys.job_key(job_id)


def _retry(window: int) -> int:
    # Bounded lifecycle-based hint: a lease/window, never a daily-quota reset.
    return max(1, min(MAX_RETRY_HINT, window))


def _identity(request: AdmissionRequest, *, job_id: str | None = None) -> dict[str, str]:
    return {
        "binding": request.binding,
        "digest": request.digest,
        "idempotencyKey": request.idempotency_key,
        "jobId": request.job_id if job_id is None else job_id,
        "tool": request.tool,
    }


def _json_value(value: dict[str, str]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _valid_job_id(value: object) -> bool:
    return isinstance(value, str) and JOB_ID_RE.fullmatch(value) is not None


def _memory_descriptor_problem(
    descriptor: object, request: AdmissionRequest, now: int
) -> str | None:
    """Validate a descriptor for the deterministic memory double only.

    The Redis admission path never calls this helper: descriptor parsing and
    rule-key validation happen solely inside the Lua script.
    """
    if not isinstance(descriptor, dict):
        return "E_UNAVAILABLE"
    if (
        not isinstance(descriptor.get("binding"), str)
        or not isinstance(descriptor.get("digest"), str)
        or not isinstance(descriptor.get("idempotencyKey"), str)
        or not isinstance(descriptor.get("tool"), str)
    ):
        return "E_UNAVAILABLE"
    if (
        descriptor.get("binding") != request.binding
        or descriptor.get("digest") != request.digest
        or descriptor.get("idempotencyKey") != request.idempotency_key
        or descriptor.get("tool") != request.tool
    ):
        return "E_HANDLE_INVALID"
    window_start = descriptor.get("windowStart")
    window_end = descriptor.get("windowEnd")
    if (
        isinstance(window_start, bool)
        or not isinstance(window_start, int)
        or isinstance(window_end, bool)
        or not isinstance(window_end, int)
        or window_start < 0
        or window_start % MAX_WINDOW_SECONDS != 0
        or window_end != window_start + MAX_WINDOW_SECONDS
    ):
        return "E_UNAVAILABLE"
    if window_end <= now or window_start > now:
        return "E_HANDLE_INVALID"
    rules = descriptor.get("rules")
    if not isinstance(rules, list) or len(rules) != len(RULE_SCOPES):
        return "E_UNAVAILABLE"
    for rule, scope in zip(rules, RULE_SCOPES, strict=True):
        if not isinstance(rule, dict):
            return "E_UNAVAILABLE"
        key = rule.get("key")
        limit = rule.get("limit")
        if (
            not isinstance(key, str)
            or isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit < 1
            or limit > MAX_RULE_LIMIT
        ):
            return "E_UNAVAILABLE"
        match = RULE_KEY_RE.fullmatch(key)
        if match is None:
            return "E_UNAVAILABLE"
        found_scope, bucket, window = match.groups()
        if (
            found_scope != scope
            or HEX64_RE.fullmatch(bucket) is None
            or window != str(window_start)
            or key != f"rl:{scope}:{bucket}:{window}"
            or (scope == "session-daily" and bucket != request.binding)
            or (scope == "global-daily" and bucket != GLOBAL_BUCKET)
        ):
            return "E_UNAVAILABLE"
    return None


def _text(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        try:
            return value.decode("ascii")
        except UnicodeDecodeError:
            return None
    return None


def _int_value(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = _text(value)
    if text is None or not text.isdigit():
        return None
    return int(text)


def _parse_admission_result(raw: object, window: int) -> AdmissionResult:
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        raise AdmissionUnavailable()
    tag = _text(raw[0])
    if tag == "ACCEPTED" and len(raw) == 2:
        job_id = _text(raw[1])
        if job_id is None or not _valid_job_id(job_id):
            raise AdmissionUnavailable()
        return AdmissionResult(True, job_id=job_id)
    if tag == "REPLAY" and len(raw) == 2:
        job_id = _text(raw[1])
        if job_id is None or not _valid_job_id(job_id):
            raise AdmissionUnavailable()
        return AdmissionResult(False, replay=True, job_id=job_id)
    if tag == "REJECT" and len(raw) >= 2:
        code = _text(raw[1])
        if code is None or code not in REJECT_CODES:
            raise AdmissionUnavailable()
        if code == "E_RATE_LIMITED":
            hint = _int_value(raw[2]) if len(raw) >= 3 else None
            if hint is None or hint < 1 or hint > MAX_RETRY_HINT:
                hint = _retry(window)
            return AdmissionResult(False, code=code, retry_after=hint)
        return AdmissionResult(False, code=code)
    raise AdmissionUnavailable()


def _validate_purge_budget(max_keys: int, max_iterations: int) -> None:
    if (
        isinstance(max_keys, bool)
        or not isinstance(max_keys, int)
        or max_keys < 1
        or max_keys > PURGE_MAX_KEYS
        or isinstance(max_iterations, bool)
        or not isinstance(max_iterations, int)
        or max_iterations < 1
        or max_iterations > PURGE_MAX_ITERATIONS
    ):
        raise ValueError("invalid purge budget")


class MemoryAdmission:
    """Deterministic equivalent for offline tests; no Redis dependency."""

    def __init__(self, now: Callable[[], int] = lambda: 0) -> None:
        self._clock = now
        self._descriptors: dict[str, tuple[dict[str, Any], int]] = {}
        self._indexes: dict[str, tuple[set[str], int]] = {}
        self._counters: dict[str, tuple[int, int]] = {}
        self._idem: dict[str, tuple[dict[str, str], int]] = {}
        self._active: dict[str, tuple[set[str], int]] = {}
        self._queue: list[str] = []
        self._queue_expiry = 0
        self._jobs: dict[str, tuple[str, str, int]] = {}
        self._session_jobs: dict[str, tuple[set[str], int]] = {}
        self._stream: list[tuple[str, str]] = []
        self._next_stream_id = 1
        self._group_ready = False
        self._delivered: set[str] = set()
        self._pending: dict[str, tuple[str, int, int]] = {}
        self._inputs: dict[str, tuple[str, int]] = {}
        self._results: dict[str, tuple[str, int]] = {}
        self._dead_stream: list[tuple[str, int]] = []

    def _now(self) -> int:
        return int(self._clock())

    def _prune(self) -> None:
        now = self._now()
        for key, (_, expiry) in list(self._descriptors.items()):
            if expiry <= now:
                del self._descriptors[key]
        for binding, (_, expiry) in list(self._indexes.items()):
            if expiry <= now:
                del self._indexes[binding]
        for key, (_, expiry) in list(self._counters.items()):
            if expiry <= now:
                del self._counters[key]
        for key, (_, expiry) in list(self._idem.items()):
            if expiry <= now:
                del self._idem[key]
        for binding, (_, expiry) in list(self._active.items()):
            if expiry <= now:
                del self._active[binding]
        for job_id, (_, _, expiry) in list(self._jobs.items()):
            if expiry <= now:
                del self._jobs[job_id]
        for binding, (_, expiry) in list(self._session_jobs.items()):
            if expiry <= now:
                del self._session_jobs[binding]
        for job_id, (_, expiry) in list(self._inputs.items()):
            if expiry <= now:
                del self._inputs[job_id]
        for job_id, (_, expiry) in list(self._results.items()):
            if expiry <= now:
                del self._results[job_id]
        self._dead_stream = [
            (job_id, expiry) for job_id, expiry in self._dead_stream if expiry > now
        ]
        if self._queue_expiry <= now:
            self._queue.clear()

    async def stage_descriptor(
        self, handle: str, descriptor: dict[str, Any], ttl_seconds: int
    ) -> None:
        ttl = require_positive_ttl(ttl_seconds)
        self._prune()
        key = descriptor_key(handle)
        if key in self._descriptors:
            raise ValueError("descriptor already exists")
        expiry = self._now() + ttl
        stored = dict(descriptor)
        self._descriptors[key] = (stored, expiry)
        binding = stored.get("binding")
        if isinstance(binding, str) and HEX64_RE.fullmatch(binding) is not None:
            existing = self._indexes.get(binding)
            if existing is None:
                self._indexes[binding] = ({key}, expiry)
            else:
                existing[0].add(key)
                self._indexes[binding] = (existing[0], max(existing[1], expiry))

    async def admit(self, request: AdmissionRequest) -> AdmissionResult:
        request.validated()
        self._prune()
        now = self._now()
        idem = idem_key(request.binding, request.idempotency_key)
        existing = self._idem.get(idem)
        if existing is not None:
            identity, _ = existing
            if (
                identity.get("binding") != request.binding
                or identity.get("digest") != request.digest
                or identity.get("idempotencyKey") != request.idempotency_key
                or identity.get("tool") != request.tool
            ):
                return AdmissionResult(False, code="E_INPUT_INVALID")
            original = identity.get("jobId")
            job = None
            if isinstance(original, str) and _valid_job_id(original):
                job = self._jobs.get(original)
            if job is None or job[0] != request.binding:
                return AdmissionResult(False, code="E_HANDLE_INVALID")
            return AdmissionResult(False, replay=True, job_id=original)

        key = descriptor_key(request.handle)
        entry = self._descriptors.get(key)
        if entry is None:
            return AdmissionResult(False, code="E_HANDLE_INVALID")
        descriptor = entry[0]
        problem = _memory_descriptor_problem(descriptor, request, now)
        if problem is not None:
            return AdmissionResult(False, code=problem)
        index = self._indexes.get(request.binding)
        if index is None or key not in index[0] or index[1] <= now:
            return AdmissionResult(False, code="E_HANDLE_INVALID")
        if request.job_id in self._jobs:
            return AdmissionResult(False, code="E_INPUT_INVALID")

        active_existing = self._active.get(request.binding)
        active_members = active_existing[0] if active_existing is not None else set()
        stale_active: list[str] = []
        live_active = 0
        for member in active_members:
            if not _valid_job_id(member):
                return AdmissionResult(False, code="E_UNAVAILABLE")
            job = self._jobs.get(member)
            if job is not None:
                live_active += 1
            else:
                stale_active.append(member)
        stale_queue: list[str] = []
        live_queue: list[str] = []
        for member in self._queue:
            if not _valid_job_id(member):
                return AdmissionResult(False, code="E_UNAVAILABLE")
            job = self._jobs.get(member)
            if job is not None:
                live_queue.append(member)
            else:
                stale_queue.append(member)

        hint = _retry(request.window)
        if live_active >= request.active_cap:
            return AdmissionResult(False, code="E_RATE_LIMITED", retry_after=hint)
        if len(live_queue) >= request.queue_cap:
            return AdmissionResult(False, code="E_RATE_LIMITED", retry_after=hint)

        rules = descriptor["rules"]
        window_end = int(descriptor["windowEnd"])
        for rule in rules:
            counter = self._counters.get(rule["key"])
            if counter is not None and counter[0] >= int(rule["limit"]):
                return AdmissionResult(False, code="E_RATE_LIMITED", retry_after=hint)

        # Commit phase: all validations completed before the first mutation.
        if stale_active:
            active_members.difference_update(stale_active)
            if not active_members:
                self._active.pop(request.binding, None)
        if stale_queue:
            self._queue = live_queue
        del self._descriptors[key]
        index[0].discard(key)
        if not index[0]:
            self._indexes.pop(request.binding, None)
        for rule in rules:
            rule_key = str(rule["key"])
            previous = self._counters.get(rule_key)
            count = (previous[0] if previous is not None else 0) + 1
            self._counters[rule_key] = (count, window_end)
        active_set = self._active.get(request.binding, (set(), 0))[0]
        active_set.add(request.job_id)
        self._active[request.binding] = (
            active_set,
            now + ACTIVE_QUEUE_TTL_SECONDS,
        )
        self._queue = [request.job_id, *live_queue]
        self._queue_expiry = now + ACTIVE_QUEUE_TTL_SECONDS
        record = JobRecord(
            job_id=request.job_id,
            session_binding=request.binding,
            tool=request.tool,
            state="queued",
            progress=0,
            phase="queued",
            created_at=now,
            updated_at=now,
            expires_at=now + JOB_TTL_SECONDS,
            cancel_requested=False,
        )
        self._jobs[request.job_id] = (
            request.binding,
            record.to_json(),
            now + JOB_TTL_SECONDS,
        )
        session_set = self._session_jobs.get(request.binding, (set(), 0))[0]
        session_set.add(request.job_id)
        self._session_jobs[request.binding] = (
            session_set,
            now + SESSION_JOBS_TTL_SECONDS,
        )
        self._idem[idem] = (_identity(request), now + IDEMPOTENCY_TTL_SECONDS)
        entry_id = f"{self._next_stream_id}-0"
        self._next_stream_id += 1
        self._stream.append((entry_id, request.job_id))
        return AdmissionResult(True, job_id=request.job_id)

    async def state(self) -> dict[str, int]:
        self._prune()
        return {
            "counters": sum(value for value, _ in self._counters.values()),
            "active": sum(len(members) for members, _ in self._active.values()),
            "queue": len(self._queue),
            "jobs": len(self._jobs),
            "stream": len(self._stream),
        }

    async def release_capacity(self, binding: str, job_id: str) -> None:
        keys.validate_binding(binding)
        keys.validate_job_id(job_id)
        self._prune()
        entry = self._active.get(binding)
        if entry is not None:
            entry[0].discard(job_id)
            if not entry[0]:
                del self._active[binding]
        self._queue = [member for member in self._queue if member != job_id]

    async def purge_binding(
        self,
        binding: str,
        *,
        max_keys: int = PURGE_MAX_KEYS,
        max_iterations: int = PURGE_MAX_ITERATIONS,
    ) -> PurgeResult:
        keys.validate_binding(binding)
        _validate_purge_budget(max_keys, max_iterations)
        self._prune()
        budget = max_keys
        iterations_left = max_iterations
        deleted = 0
        complete = True
        scan_page = 100

        def process_set_page(
            ordered: list[str],
            position: int,
            action: Callable[[str], None],
        ) -> int:
            nonlocal budget, iterations_left
            if position >= len(ordered) or budget <= 0 or iterations_left <= 0:
                return position
            iterations_left -= 1
            page = ordered[position : position + scan_page]
            consumed = 0
            for member in page:
                if budget <= 0:
                    break
                budget -= 1
                action(member)
                consumed += 1
            return position + consumed

        index = self._indexes.get(binding)
        if index is not None:
            members, _ = index

            def remove_descriptor(member: str) -> None:
                nonlocal deleted
                if (
                    re.fullmatch(r"admit:hdl_[0-9a-f]{64}", member) is not None
                    and self._descriptors.pop(member, None) is not None
                ):
                    deleted += 1
                members.discard(member)

            ordered = sorted(members)
            position = 0
            while position < len(ordered) and budget > 0 and iterations_left > 0:
                next_position = process_set_page(ordered, position, remove_descriptor)
                if next_position == position:
                    break
                position = next_position
            if members:
                complete = False
            else:
                del self._indexes[binding]

        def remove_job_candidate(job_id: str) -> None:
            nonlocal deleted
            if self._jobs.pop(job_id, None) is not None:
                deleted += 1
            if self._inputs.pop(job_id, None) is not None:
                deleted += 1
            if self._results.pop(job_id, None) is not None:
                deleted += 1
            self._queue = [member for member in self._queue if member != job_id]
            session = self._session_jobs.get(binding)
            if session is not None:
                session[0].discard(job_id)
            active = self._active.get(binding)
            if active is not None:
                active[0].discard(job_id)

        session_entry = self._session_jobs.get(binding)
        if session_entry is not None:

            def remove_session_member(job_id: str) -> None:
                if _valid_job_id(job_id):
                    remove_job_candidate(job_id)
                else:
                    session_entry[0].discard(job_id)

            ordered = sorted(session_entry[0])
            position = 0
            while position < len(ordered) and budget > 0 and iterations_left > 0:
                next_position = process_set_page(
                    ordered, position, remove_session_member
                )
                if next_position == position:
                    break
                position = next_position
            if session_entry[0]:
                complete = False
            else:
                del self._session_jobs[binding]

        active_entry = self._active.get(binding)
        if active_entry is not None:

            def remove_active_member(job_id: str) -> None:
                if _valid_job_id(job_id):
                    remove_job_candidate(job_id)
                else:
                    active_entry[0].discard(job_id)

            ordered = sorted(active_entry[0])
            position = 0
            while position < len(ordered) and budget > 0 and iterations_left > 0:
                next_position = process_set_page(
                    ordered, position, remove_active_member
                )
                if next_position == position:
                    break
                position = next_position
            if active_entry[0]:
                complete = False
            else:
                del self._active[binding]

        prefix = f"idem:{binding}:"
        idem_keys = sorted(key for key in self._idem if key.startswith(prefix))
        idem_position = 0
        while (
            idem_position < len(idem_keys)
            and iterations_left > 0
            and budget > 0
        ):
            iterations_left -= 1
            page = idem_keys[idem_position : idem_position + scan_page]
            consumed = 0
            for key in page:
                if budget <= 0:
                    break
                budget -= 1
                if self._idem.pop(key, None) is not None:
                    deleted += 1
                consumed += 1
            idem_position += consumed
            if consumed < len(page):
                break
        if any(key.startswith(prefix) for key in self._idem):
            complete = False
        return PurgeResult(deleted=deleted, complete=complete)

    # --- Worker lifecycle methods (T-024C) --------------------------------
    def _load_record(self, job_id: str) -> tuple[str, JobRecord | None]:
        self._prune()
        entry = self._jobs.get(job_id)
        if entry is None:
            return "missing", None
        try:
            record = JobRecord.from_json(entry[1])
        except ValueError:
            return "invalid", None
        if (
            record is None
            or record.job_id != job_id
            or record.session_binding != entry[0]
        ):
            return "invalid", None
        return "ok", record

    def _save_record(self, job_id: str, record: JobRecord, expiry: int) -> None:
        self._jobs[job_id] = (record.session_binding, record.to_json(), expiry)

    def _release_capacity_memory(self, binding: str, job_id: str) -> None:
        active = self._active.get(binding)
        if active is not None:
            active[0].discard(job_id)
            if not active[0]:
                del self._active[binding]
        self._queue = [member for member in self._queue if member != job_id]
        if not self._queue:
            self._queue_expiry = 0

    def _apply_terminal_memory(
        self,
        job_id: str,
        record: JobRecord,
        *,
        state: str,
        now: int,
        ttl: int,
        error_code: str | None,
        result_json: str | None,
    ) -> None:
        binding = record.session_binding
        self._release_capacity_memory(binding, job_id)
        self._inputs.pop(job_id, None)
        if state == "succeeded":
            assert result_json is not None
            self._results[job_id] = (result_json, now + ttl)
            record.progress = 100
            record.error = None
        else:
            self._results.pop(job_id, None)
            assert error_code is not None
            record.error = {
                "code": error_code,
                "message": TERMINAL_ERRORS[error_code],
            }
        record.state = state
        record.phase = {
            "succeeded": "completed",
            "failed": "failed",
            "cancelled": "cancelled",
            "expired": "expired",
        }[state]
        record.updated_at = now
        record.terminal_at = now
        record.expires_at = now + ttl
        record.lease_until = None
        record.claim_token = None
        record.cancel_requested = state == "cancelled"
        self._save_record(job_id, record, now + ttl)
        if state == "failed":
            self._dead_stream.append((job_id, now + DEAD_STREAM_TTL_SECONDS))

    async def ensure_group(self) -> None:
        self._group_ready = True

    async def read_new(
        self, consumer: str, *, block_ms: int = 0
    ) -> StreamDelivery | None:
        validate_consumer(consumer)
        if not isinstance(block_ms, int) or isinstance(block_ms, bool) or block_ms < 0:
            raise ValueError("invalid wait bound")
        if not self._group_ready:
            raise WorkerUnavailable()
        self._prune()
        now = self._now()
        for entry_id, job_id in self._stream:
            if entry_id in self._delivered:
                continue
            self._delivered.add(entry_id)
            self._pending[entry_id] = (consumer, 1, now)
            valid_job = JOB_ID_RE.fullmatch(job_id) is not None
            return StreamDelivery(
                entry_id,
                job_id if valid_job else None,
                1,
                False,
            )
        return None

    async def auto_claim(
        self, consumer: str, *, min_idle_ms: int
    ) -> StreamDelivery | None:
        validate_consumer(consumer)
        if (
            not isinstance(min_idle_ms, int)
            or isinstance(min_idle_ms, bool)
            or min_idle_ms < 0
        ):
            raise ValueError("invalid idle bound")
        self._prune()
        now = self._now()
        for entry_id, job_id in self._stream:
            pending = self._pending.get(entry_id)
            if pending is None:
                continue
            _owner, delivery_count, last_delivered = pending
            if (now - last_delivered) * 1000 < min_idle_ms:
                continue
            new_count = delivery_count + 1
            self._pending[entry_id] = (consumer, new_count, now)
            valid_job = JOB_ID_RE.fullmatch(job_id) is not None
            return StreamDelivery(
                entry_id,
                job_id if valid_job else None,
                new_count,
                True,
            )
        return None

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
            not isinstance(lease_seconds, int)
            or isinstance(lease_seconds, bool)
            or lease_seconds < 1
            or lease_seconds > 600
            or not isinstance(delivery_count, int)
            or isinstance(delivery_count, bool)
            or delivery_count < 1
            or delivery_count > 1_000_000
            or not isinstance(result_retention, int)
            or isinstance(result_retention, bool)
            or result_retention < 1
            or result_retention > RESULT_HARD_CAP_SECONDS
            or not isinstance(reclaimed, bool)
        ):
            raise ValueError("invalid claim arguments")
        status, record = self._load_record(job_id)
        if status == "missing":
            return ClaimOutcome("gone")
        if status != "ok" or record is None:
            return ClaimOutcome("unavailable")
        if record.state in TERMINAL_STATES:
            return ClaimOutcome("terminal", terminal_state=record.state)
        now = self._now()
        if now >= record.expires_at:
            return ClaimOutcome("gone")
        if record.state != "queued":
            if record.state != "running":
                return ClaimOutcome("unavailable")
            if not reclaimed:
                return ClaimOutcome("not_eligible")
            if record.lease_until is not None and now <= record.lease_until:
                return ClaimOutcome("not_eligible")
        ttl = result_ttl(result_retention)
        if delivery_count > MAX_DELIVERY_ATTEMPTS:
            self._apply_terminal_memory(
                job_id,
                record,
                state="failed",
                now=now,
                ttl=ttl,
                error_code="E_INTERNAL",
                result_json=None,
            )
            return ClaimOutcome("failed_exhausted", terminal_state="failed")
        entry = self._jobs[job_id]
        record.state = "running"
        if record.progress < 5:
            record.progress = 5
        record.phase = "running"
        record.updated_at = now
        record.lease_until = now + lease_seconds
        record.claim_token = claim_token
        record.terminal_at = None
        record.error = None
        self._save_record(job_id, record, entry[2])
        self._release_queue_memory(job_id)
        return ClaimOutcome(
            "claimed",
            claimed=ClaimedJob(
                job_id=job_id,
                tool=record.tool,
                cancel_requested=record.cancel_requested,
            ),
        )

    def _release_queue_memory(self, job_id: str) -> None:
        self._queue = [member for member in self._queue if member != job_id]
        if not self._queue:
            self._queue_expiry = 0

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
            not isinstance(progress, int)
            or isinstance(progress, bool)
            or progress < 0
            or progress > 100
            or not isinstance(lease_seconds, int)
            or isinstance(lease_seconds, bool)
            or lease_seconds < 1
            or lease_seconds > 600
        ):
            raise ValueError("invalid progress arguments")
        status, record = self._load_record(job_id)
        if status == "missing":
            return ProgressOutcome("gone")
        if status != "ok" or record is None:
            return ProgressOutcome("unavailable")
        if record.state in TERMINAL_STATES:
            return ProgressOutcome("terminal")
        if record.state != "running" or record.claim_token != claim_token:
            return ProgressOutcome("stale")
        now = self._now()
        if record.lease_until is None or now >= record.lease_until:
            return ProgressOutcome("lease_expired")
        entry = self._jobs[job_id]
        if progress > record.progress:
            record.progress = progress
        record.phase = phase
        record.updated_at = now
        record.lease_until = now + lease_seconds
        self._save_record(job_id, record, entry[2])
        return ProgressOutcome("ok", cancel_requested=record.cancel_requested)

    async def request_cancel(
        self, binding: str, job_id: str, *, result_retention: int
    ) -> CancelOutcome:
        keys.validate_binding(binding)
        keys.validate_job_id(job_id)
        if (
            not isinstance(result_retention, int)
            or isinstance(result_retention, bool)
            or result_retention < 1
            or result_retention > RESULT_HARD_CAP_SECONDS
        ):
            raise ValueError("invalid retention")
        status, record = self._load_record(job_id)
        if status == "missing":
            return CancelOutcome("not_found")
        if status != "ok" or record is None:
            return CancelOutcome("unavailable")
        if record.session_binding != binding:
            return CancelOutcome("not_found")
        if record.state in TERMINAL_STATES:
            return CancelOutcome("terminal", state=record.state)
        now = self._now()
        if now >= record.expires_at:
            return CancelOutcome("not_found")
        if record.state == "running":
            entry = self._jobs[job_id]
            record.cancel_requested = True
            record.updated_at = now
            record.phase = "cancelling"
            self._save_record(job_id, record, entry[2])
            return CancelOutcome("cancel_requested", state="running")
        if record.state != "queued":
            return CancelOutcome("unavailable")
        ttl = result_ttl(result_retention)
        self._apply_terminal_memory(
            job_id,
            record,
            state="cancelled",
            now=now,
            ttl=ttl,
            error_code="E_CANCELLED",
            result_json=None,
        )
        return CancelOutcome("cancelled", state="cancelled")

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
            not isinstance(result_retention, int)
            or isinstance(result_retention, bool)
            or result_retention < 1
            or result_retention > RESULT_HARD_CAP_SECONDS
        ):
            raise ValueError("invalid retention")
        if state == "succeeded":
            if result_json is None:
                raise ValueError("invalid result")
        elif error_code is None or error_code not in TERMINAL_ERRORS:
            raise ValueError("invalid error code")
        status, record = self._load_record(job_id)
        if status == "missing":
            return TerminalOutcome("gone")
        if status != "ok" or record is None:
            return TerminalOutcome("unavailable")
        if record.state in TERMINAL_STATES:
            return TerminalOutcome("already_terminal", state=record.state)
        if record.state != "running":
            return TerminalOutcome("not_ready")
        if record.claim_token != claim_token:
            return TerminalOutcome("stale")
        now = self._now()
        if state == "succeeded":
            if result_json is None:
                return TerminalOutcome("unavailable")
            try:
                validate_result_json(job_id, record.tool, result_json)
            except ValueError:
                return TerminalOutcome("unavailable")
        ttl = result_ttl(result_retention)
        self._apply_terminal_memory(
            job_id,
            record,
            state=state,
            now=now,
            ttl=ttl,
            error_code=None if state == "succeeded" else error_code,
            result_json=result_json if state == "succeeded" else None,
        )
        return TerminalOutcome("ok", state=state)

    async def ack(self, entry_id: str) -> bool:
        validate_stream_entry_id(entry_id)
        self._prune()
        return self._pending.pop(entry_id, None) is not None

    async def cleanup_stream(self, *, max_entries: int) -> StreamCleanupResult:
        if (
            not isinstance(max_entries, int)
            or isinstance(max_entries, bool)
            or max_entries < 1
            or max_entries > STREAM_CLEANUP_MAX_ENTRIES
        ):
            raise ValueError("invalid cleanup bound")
        self._prune()
        examined = 0
        deleted = 0
        index = 0
        while index < len(self._stream) and examined < max_entries:
            entry_id, job_id = self._stream[index]
            examined += 1
            eligible = JOB_ID_RE.fullmatch(job_id) is None
            if not eligible:
                entry = self._jobs.get(job_id)
                if entry is None:
                    eligible = True
                else:
                    try:
                        record = JobRecord.from_json(entry[1])
                    except ValueError:
                        record = None
                    if record is not None and record.state in TERMINAL_STATES:
                        eligible = True
            if eligible:
                self._stream.pop(index)
                self._pending.pop(entry_id, None)
                deleted += 1
            else:
                index += 1
        complete = index >= len(self._stream) and examined < max_entries
        return StreamCleanupResult(
            deleted=deleted,
            examined=examined,
            complete=complete,
        )

    # --- Deterministic test helpers (memory double only) ------------------
    def seed_input_for_test(
        self, job_id: str, value: str, ttl_seconds: int = RESULT_HARD_CAP_SECONDS
    ) -> None:
        keys.validate_job_id(job_id)
        ttl = require_positive_ttl(ttl_seconds)
        self._prune()
        self._inputs[job_id] = (value, self._now() + ttl)

    def input_for_test(self, job_id: str) -> str | None:
        keys.validate_job_id(job_id)
        self._prune()
        entry = self._inputs.get(job_id)
        return entry[0] if entry is not None else None

    def result_for_test(self, job_id: str) -> str | None:
        keys.validate_job_id(job_id)
        self._prune()
        entry = self._results.get(job_id)
        return entry[0] if entry is not None else None

    def job_record_for_test(self, job_id: str) -> JobRecord | None:
        keys.validate_job_id(job_id)
        status, record = self._load_record(job_id)
        if status == "invalid":
            raise ValueError("invalid job record")
        return record

    def dead_stream_for_test(self) -> list[str]:
        self._prune()
        return [job_id for job_id, _expiry in self._dead_stream]


class RedisAdmission:
    """Production admission over one private Redis Lua boundary.

    Every operation crosses the client with only fixed key shapes and bounded
    arguments. Staged descriptors and dynamic rule keys never appear in the
    keys or arguments passed to the client, nor in the returned value.
    """

    def __init__(self, client: RedisAdmissionClient) -> None:
        self._client = client

    @classmethod
    def from_url(cls, url: str) -> RedisAdmission:
        client = cast(RedisAdmissionClient, Redis.from_url(url))
        return cls(client)

    async def admit(self, request: AdmissionRequest) -> AdmissionResult:
        request.validated()
        idem_hash = idempotency_hash(request.binding, request.idempotency_key)
        script_keys = [
            descriptor_key(request.handle),
            index_key(request.binding),
            keys.idempotency_key(request.binding, idem_hash),
            active_key(request.binding),
            QUEUE_KEY,
            job_key(request.job_id),
            keys.session_jobs_key(request.binding),
            STREAM_KEY,
        ]
        arguments = [
            request.binding,
            request.digest,
            request.idempotency_key,
            request.tool,
            request.job_id,
            str(request.active_cap),
            str(request.queue_cap),
            str(request.window),
        ]
        try:
            raw = await self._client.eval(
                _ADMISSION_LUA, len(script_keys), *script_keys, *arguments
            )
        except Exception:
            raise AdmissionUnavailable() from None
        return _parse_admission_result(raw, request.window)

    async def state(self) -> dict[str, int]:
        try:
            raw = await self._client.eval(_STATE_LUA, 0)
        except Exception:
            raise AdmissionUnavailable() from None
        if not isinstance(raw, (list, tuple)) or len(raw) != 5:
            raise AdmissionUnavailable()
        values = [_int_value(item) for item in raw]
        if any(value is None or value < 0 for value in values):
            raise AdmissionUnavailable()
        counters, active, queue, jobs, stream = (
            int(value) for value in values if value is not None
        )
        return {
            "counters": counters,
            "active": active,
            "queue": queue,
            "jobs": jobs,
            "stream": stream,
        }

    async def release_capacity(self, binding: str, job_id: str) -> None:
        keys.validate_binding(binding)
        keys.validate_job_id(job_id)
        script_keys = [active_key(binding), QUEUE_KEY]
        try:
            raw = await self._client.eval(
                _RELEASE_LUA, len(script_keys), *script_keys, job_id, binding
            )
        except Exception:
            raise AdmissionUnavailable() from None
        if not isinstance(raw, (list, tuple)) or len(raw) != 1 or _text(raw[0]) != "OK":
            raise AdmissionUnavailable()

    async def purge_binding(
        self,
        binding: str,
        *,
        max_keys: int = PURGE_MAX_KEYS,
        max_iterations: int = PURGE_MAX_ITERATIONS,
    ) -> PurgeResult:
        keys.validate_binding(binding)
        _validate_purge_budget(max_keys, max_iterations)
        script_keys = [
            index_key(binding),
            keys.session_jobs_key(binding),
            active_key(binding),
            QUEUE_KEY,
        ]
        arguments = [binding, str(max_keys), str(max_iterations)]
        try:
            raw = await self._client.eval(
                _PURGE_LUA, len(script_keys), *script_keys, *arguments
            )
        except Exception:
            raise AdmissionUnavailable() from None
        if not isinstance(raw, (list, tuple)) or len(raw) != 2:
            raise AdmissionUnavailable()
        deleted = _int_value(raw[0])
        complete_value = _int_value(raw[1])
        if deleted is None or deleted < 0 or complete_value not in (0, 1):
            raise AdmissionUnavailable()
        return PurgeResult(deleted=deleted, complete=complete_value == 1)
