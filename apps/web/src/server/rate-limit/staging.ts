/** Server-only D-046 staging. Builds a one-use opaque handle and the three
 * daily quota rules without charging them. Descriptors stay in private Redis;
 * only the handle and permitted submission fields leave this process. */

import { randomBytes } from "node:crypto";
import { createClient, type RedisClientType } from "redis";
import type { ServerEnv } from "@/server/config/env";
import { isValidSessionId } from "@/server/session/id";
import type { Clock } from "@/server/session/types";
import { StagingUnavailableError } from "./errors";
import { ruleKey } from "./limiter";
import { dailyRules } from "./service";

const MAX_TTL = 60;
const MAX_DESCRIPTOR_BYTES = 4096;
const BUCKET_PATTERN = /^[0-9a-f]{64}$/;
const TOOL_ALLOWLIST = new Set([
  "resume_analyzer",
  "jd_analyzer",
  "gap_finder",
  "questionnaire",
  "resume_creator",
  "cover_letter",
]);
export const STAGING_PURGE_MAX_KEYS = 500;
export const STAGING_PURGE_MAX_ITERATIONS = 50;

export interface StagedRule {
  key: string;
  limit: number;
}

export interface AdmissionDescriptor {
  binding: string;
  digest: string;
  idempotencyKey: string;
  tool: string;
  rules: StagedRule[];
  windowStart: number;
  windowEnd: number;
}

export interface StagedAdmission {
  handle: string;
  expiresAt: number;
}

export interface StagingPurgeResult {
  deleted: number;
  complete: boolean;
}

export interface StageWrite {
  sessionKey: string;
  descriptorKey: string;
  descriptor: string;
  indexKey: string;
  ttlSeconds: number;
}

export type StageWriteResult = "staged" | "session_missing" | "conflict" | "unavailable";

export interface StagingStore {
  /** Atomically verifies the live session and writes descriptor + index TTLs. */
  stage(write: StageWrite): Promise<StageWriteResult>;
  /** Bounded, idempotent invalidation of one binding's staged handles. */
  invalidate(
    indexKey: string,
    maxKeys: number,
    maxIterations: number,
  ): Promise<StagingPurgeResult>;
}

const STAGE_LUA = `
local session_key = KEYS[1]
local descriptor_key = KEYS[2]
local index_key = KEYS[3]
local ttl = tonumber(ARGV[1])
local descriptor = ARGV[2]
local member = ARGV[3]
if not ttl or ttl ~= math.floor(ttl) or ttl <= 0 or ttl > 60 then return {'UNAVAILABLE'} end
if type(descriptor) ~= 'string' or type(member) ~= 'string' or member ~= descriptor_key then
  return {'UNAVAILABLE'}
end
local session_type = redis.call('TYPE', session_key).ok
if session_type == 'none' then return {'SESSION_MISSING'} end
if session_type ~= 'hash' then return {'UNAVAILABLE'} end
local descriptor_type = redis.call('TYPE', descriptor_key).ok
if descriptor_type ~= 'none' then return {'CONFLICT'} end
local index_type = redis.call('TYPE', index_key).ok
if index_type ~= 'none' and index_type ~= 'set' then return {'UNAVAILABLE'} end
-- All checks precede the first write.
redis.call('SET', descriptor_key, descriptor, 'EX', ttl)
redis.call('SADD', index_key, member)
local current_ttl = redis.call('TTL', index_key)
if current_ttl < ttl then
  redis.call('EXPIRE', index_key, ttl)
end
return {'STAGED'}
`;

const INVALIDATE_LUA = `
local index_key = KEYS[1]
local max_keys = tonumber(ARGV[1])
local max_iterations = tonumber(ARGV[2])
if not max_keys or max_keys ~= math.floor(max_keys) or max_keys < 1 or max_keys > 500 then
  return {'UNAVAILABLE'}
end
if not max_iterations or max_iterations ~= math.floor(max_iterations)
  or max_iterations < 1 or max_iterations > 50 then
  return {'UNAVAILABLE'}
end
local index_type = redis.call('TYPE', index_key).ok
if index_type == 'none' then return {0, 1} end
if index_type ~= 'set' then return {'UNAVAILABLE'} end
local candidates = {}
local cursor = '0'
local iterations = 0
local truncated = false
repeat
  local result = redis.call('SSCAN', index_key, cursor, 'COUNT', 100)
  cursor = tostring(result[1])
  local members = result[2]
  for i = 1, #members do
    if #candidates < max_keys then
      candidates[#candidates + 1] = members[i]
    else
      truncated = true
      break
    end
  end
  iterations = iterations + 1
  if truncated then break end
until cursor == '0' or iterations >= max_iterations
if cursor ~= '0' then truncated = true end
local deleted = 0
for i = 1, #candidates do
  local member = candidates[i]
  if type(member) == 'string' and #member == 74
    and string.match(member, '^admit:hdl_[0-9a-f]+$') then
    deleted = deleted + redis.call('DEL', member)
  end
  redis.call('SREM', index_key, member)
end
local remaining = redis.call('SCARD', index_key)
if remaining == 0 then
  redis.call('DEL', index_key)
  return {deleted, 1}
end
return {deleted, 0}
`;

function validTtl(ttlSeconds: number): boolean {
  return Number.isInteger(ttlSeconds) && ttlSeconds > 0 && ttlSeconds <= MAX_TTL;
}

/** Deterministic offline store; keys are pseudonymous and all writes have TTLs. */
export class MemoryStagingStore implements StagingStore {
  private readonly entries = new Map<string, { value: string; expiry: number }>();
  private readonly sets = new Map<string, { members: Set<string>; expiry: number }>();
  private readonly sessions = new Set<string>();

  constructor(private readonly clock: Clock) {}

  /** Test/lifecycle helper: mirrors creating the web-owned `sess:{sid}` hash. */
  startSession(sessionId: string): void {
    if (!isValidSessionId(sessionId)) throw new Error("invalid session ID");
    this.sessions.add(`sess:${sessionId}`);
  }

  /** Test/lifecycle helper: mirrors session deletion before purge. */
  endSession(sessionId: string): void {
    if (!isValidSessionId(sessionId)) throw new Error("invalid session ID");
    this.sessions.delete(`sess:${sessionId}`);
  }

  async stage(write: StageWrite): Promise<StageWriteResult> {
    if (!validTtl(write.ttlSeconds)) throw new Error("invalid TTL");
    if (
      !/^sess:[A-Za-z0-9_-]{43}$/.test(write.sessionKey) ||
      !/^admit:hdl_[0-9a-f]{64}$/.test(write.descriptorKey) ||
      !/^admit:idx:[0-9a-f]{64}$/.test(write.indexKey) ||
      Buffer.byteLength(write.descriptor) > MAX_DESCRIPTOR_BYTES
    ) {
      throw new Error("invalid stage write");
    }
    this.prune();
    if (!this.sessions.has(write.sessionKey)) {
      // Keep the same no-write guarantee as the Redis script.
      return "session_missing";
    }
    if (this.entries.has(write.descriptorKey)) return "conflict";
    const expiry = this.clock.now() + write.ttlSeconds;
    this.entries.set(write.descriptorKey, { value: write.descriptor, expiry });
    const existing = this.sets.get(write.indexKey);
    if (existing === undefined) {
      this.sets.set(write.indexKey, {
        members: new Set([write.descriptorKey]),
        expiry,
      });
    } else {
      existing.members.add(write.descriptorKey);
      existing.expiry = Math.max(existing.expiry, expiry);
    }
    return "staged";
  }

  /** Deterministic-test-only inspection; the Redis store exposes no read path. */
  descriptorForTest(handle: string): AdmissionDescriptor | null {
    if (!/^hdl_[0-9a-f]{64}$/.test(handle)) throw new Error("invalid handle");
    this.prune();
    const entry = this.entries.get(`admit:${handle}`);
    return entry === undefined ? null : (JSON.parse(entry.value) as AdmissionDescriptor);
  }

  ttl(key: string): number | null {
    this.prune();
    const entry = this.entries.get(key);
    if (entry !== undefined) return Math.max(0, entry.expiry - this.clock.now());
    const set = this.sets.get(key);
    return set === undefined ? null : Math.max(0, set.expiry - this.clock.now());
  }

  async invalidate(
    indexKey: string,
    maxKeys: number,
    maxIterations: number,
  ): Promise<StagingPurgeResult> {
    if (!Number.isInteger(maxKeys) || maxKeys < 1 || maxKeys > STAGING_PURGE_MAX_KEYS) {
      throw new Error("invalid purge budget");
    }
    if (
      !Number.isInteger(maxIterations) ||
      maxIterations < 1 ||
      maxIterations > STAGING_PURGE_MAX_ITERATIONS
    ) {
      throw new Error("invalid purge budget");
    }
    if (!/^admit:idx:[0-9a-f]{64}$/.test(indexKey)) throw new Error("invalid index key");
    this.prune();
    const set = this.sets.get(indexKey);
    if (set === undefined) return { deleted: 0, complete: true };
    const scanCap = Math.min(maxKeys, maxIterations * 100);
    const candidates = [...set.members].slice(0, scanCap);
    let deleted = 0;
    for (const member of candidates) {
      if (/^admit:hdl_[0-9a-f]{64}$/.test(member) && this.entries.delete(member)) {
        deleted += 1;
      }
      set.members.delete(member);
    }
    const complete = set.members.size === 0;
    if (complete) this.sets.delete(indexKey);
    return { deleted, complete };
  }

  private prune(): void {
    const now = this.clock.now();
    for (const [key, entry] of this.entries) if (entry.expiry <= now) this.entries.delete(key);
    for (const [key, set] of this.sets) if (set.expiry <= now) this.sets.delete(key);
  }
}

/** Lazy Redis client; importing this module never connects. */
export class RedisStagingStore implements StagingStore {
  private clientPromise: Promise<RedisClientType> | null = null;

  constructor(private readonly url: string) {}

  private async client(): Promise<RedisClientType> {
    if (this.clientPromise === null) {
      const client = createClient({ url: this.url });
      this.clientPromise = client
        .connect()
        .then(() => client)
        .catch(() => {
          this.clientPromise = null;
          throw new StagingUnavailableError();
        });
    }
    return await this.clientPromise;
  }

  async stage(write: StageWrite): Promise<StageWriteResult> {
    if (!validTtl(write.ttlSeconds)) throw new Error("invalid TTL");
    if (
      !/^sess:[A-Za-z0-9_-]{43}$/.test(write.sessionKey) ||
      !/^admit:hdl_[0-9a-f]{64}$/.test(write.descriptorKey) ||
      !/^admit:idx:[0-9a-f]{64}$/.test(write.indexKey) ||
      Buffer.byteLength(write.descriptor) > MAX_DESCRIPTOR_BYTES
    ) {
      throw new StagingUnavailableError();
    }
    try {
      const result = await (await this.client()).eval(STAGE_LUA, {
        keys: [write.sessionKey, write.descriptorKey, write.indexKey],
        arguments: [String(write.ttlSeconds), write.descriptor, write.descriptorKey],
      });
      const values = Array.isArray(result) ? result.map(String) : [];
      if (values[0] === "STAGED") return "staged";
      if (values[0] === "SESSION_MISSING") return "session_missing";
      if (values[0] === "CONFLICT") return "conflict";
      return "unavailable";
    } catch (error) {
      if (error instanceof StagingUnavailableError) throw error;
      throw new StagingUnavailableError();
    }
  }

  async invalidate(
    indexKey: string,
    maxKeys: number,
    maxIterations: number,
  ): Promise<StagingPurgeResult> {
    if (!Number.isInteger(maxKeys) || maxKeys < 1 || maxKeys > STAGING_PURGE_MAX_KEYS) {
      throw new Error("invalid purge budget");
    }
    if (
      !Number.isInteger(maxIterations) ||
      maxIterations < 1 ||
      maxIterations > STAGING_PURGE_MAX_ITERATIONS
    ) {
      throw new Error("invalid purge budget");
    }
    if (!/^admit:idx:[0-9a-f]{64}$/.test(indexKey)) throw new Error("invalid index key");
    try {
      const result = await (await this.client()).eval(INVALIDATE_LUA, {
        keys: [indexKey],
        arguments: [String(maxKeys), String(maxIterations)],
      });
      if (!Array.isArray(result) || result.length !== 2 || String(result[0]) === "UNAVAILABLE") {
        throw new StagingUnavailableError();
      }
      return {
        deleted: Number(result[0]),
        complete: String(result[1]) === "1" || result[1] === 1,
      };
    } catch (error) {
      if (error instanceof StagingUnavailableError) throw error;
      throw new StagingUnavailableError();
    }
  }

  /** Release the lazy client; safe to call when never connected. */
  async close(): Promise<void> {
    const pending = this.clientPromise;
    this.clientPromise = null;
    if (pending === null) return;
    try {
      const client = await pending;
      await client.quit();
    } catch {
      // Connection teardown failures are irrelevant to callers/tests.
    }
  }
}

function validateBinding(value: string): void {
  if (!BUCKET_PATTERN.test(value)) throw new Error("invalid session binding");
}

function validateDigest(value: string): void {
  if (!BUCKET_PATTERN.test(value)) throw new Error("invalid request digest");
}

function validateTool(value: string): void {
  if (!TOOL_ALLOWLIST.has(value)) throw new Error("invalid tool");
}

function validateIdempotency(value: string): void {
  if (!/^[A-Za-z0-9_-]{8,128}$/.test(value)) throw new Error("invalid idempotency key");
}

function descriptorKey(handle: string): string {
  if (!/^hdl_[0-9a-f]{64}$/.test(handle)) throw new Error("invalid handle");
  return `admit:${handle}`;
}

function indexKey(binding: string): string {
  return `admit:idx:${binding}`;
}

/** Stage rules for an authenticated, live session; nothing is charged. */
export async function stageAdmission(
  store: StagingStore,
  env: ServerEnv,
  clock: Clock,
  input: {
    sessionId: string;
    binding: string;
    ipBucket: string;
    tool: string;
    idempotencyKey: string;
    digest: string;
  },
): Promise<StagedAdmission> {
  if (!isValidSessionId(input.sessionId)) throw new Error("invalid session ID");
  validateBinding(input.binding);
  validateDigest(input.digest);
  validateTool(input.tool);
  validateIdempotency(input.idempotencyKey);
  if (!BUCKET_PATTERN.test(input.ipBucket)) throw new Error("invalid ip bucket");

  const now = clock.now();
  const rules = dailyRules(input.binding, input.ipBucket, env, now);
  const windowEnd = Math.min(...rules.map((rule) => rule.windowEnd));
  const ttl = Math.max(1, Math.min(MAX_TTL, windowEnd - now));
  if (!validTtl(ttl)) throw new StagingUnavailableError();
  const handle = `hdl_${randomBytes(32).toString("hex")}`;
  const descriptor: AdmissionDescriptor = {
    binding: input.binding,
    digest: input.digest,
    idempotencyKey: input.idempotencyKey,
    tool: input.tool,
    rules: rules.map((rule) => ({ key: ruleKey(rule), limit: rule.limit })),
    windowStart: rules[0]!.windowStart,
    windowEnd,
  };
  const key = descriptorKey(handle);
  let outcome: StageWriteResult;
  try {
    outcome = await store.stage({
      sessionKey: `sess:${input.sessionId}`,
      descriptorKey: key,
      descriptor: JSON.stringify(descriptor),
      indexKey: indexKey(input.binding),
      ttlSeconds: ttl,
    });
  } catch (error) {
    if (error instanceof StagingUnavailableError) throw error;
    throw new StagingUnavailableError();
  }
  if (outcome !== "staged") throw new StagingUnavailableError();
  return { handle, expiresAt: now + ttl };
}

/** Bounded invalidation of staged handles for a binding (session purge). */
export async function invalidateStaging(
  store: StagingStore,
  binding: string,
  options: { maxKeys?: number; maxIterations?: number } = {},
): Promise<StagingPurgeResult> {
  validateBinding(binding);
  const maxKeys = options.maxKeys ?? STAGING_PURGE_MAX_KEYS;
  const maxIterations = options.maxIterations ?? STAGING_PURGE_MAX_ITERATIONS;
  if (!Number.isInteger(maxKeys) || maxKeys < 1 || maxKeys > STAGING_PURGE_MAX_KEYS) {
    throw new Error("invalid purge budget");
  }
  if (
    !Number.isInteger(maxIterations) ||
    maxIterations < 1 ||
    maxIterations > STAGING_PURGE_MAX_ITERATIONS
  ) {
    throw new Error("invalid purge budget");
  }
  try {
    return await store.invalidate(indexKey(binding), maxKeys, maxIterations);
  } catch (error) {
    if (error instanceof StagingUnavailableError) throw error;
    throw new StagingUnavailableError();
  }
}
