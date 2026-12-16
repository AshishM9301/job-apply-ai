/** Atomic all-or-none rate limiter. Keys are pseudonymous; no raw IP, header,
 * or session ID is ever stored. Every key has a positive TTL at its window end. */

import { createClient } from "redis";
import type { Clock } from "@/server/session/types";

export const RATE_LIMIT_SCOPES = [
  "ip-request",
  "ip-daily",
  "session-daily",
  "global-daily",
] as const;
export type RateLimitScope = (typeof RATE_LIMIT_SCOPES)[number];

const GLOBAL_BUCKET = "0".repeat(64);
const BUCKET_PATTERN = /^[0-9a-f]{64}$/;

export interface LimitRule {
  scope: RateLimitScope;
  bucket: string;
  limit: number;
  windowStart: number;
  windowEnd: number;
}

export interface ConsumeResult {
  allowed: boolean;
  retryAfterSeconds: number;
}

export interface RateLimitStore {
  consume(rules: LimitRule[]): Promise<ConsumeResult>;
}

/** User-safe store failure. Never carries a driver message, URL, or key. */
export class RateLimitStoreUnavailableError extends Error {
  constructor() {
    super("Rate limit storage is temporarily unavailable.");
    this.name = "RateLimitStoreUnavailableError";
  }
}

export function validateRule(rule: LimitRule): void {
  if (!RATE_LIMIT_SCOPES.includes(rule.scope)) throw new Error("Invalid rate limit scope.");
  if (!BUCKET_PATTERN.test(rule.bucket)) throw new Error("Invalid rate limit bucket.");
  if (
    !Number.isSafeInteger(rule.windowStart) ||
    !Number.isSafeInteger(rule.windowEnd) ||
    rule.windowEnd <= rule.windowStart ||
    !Number.isSafeInteger(rule.limit) ||
    rule.limit <= 0
  ) {
    throw new Error("Invalid rate limit window.");
  }
}

export function ruleKey(rule: LimitRule): string {
  validateRule(rule);
  return `rl:${rule.scope}:${rule.bucket}:${rule.windowStart}`;
}

function retryAfter(rules: LimitRule[], now: number): number {
  const remaining = Math.min(...rules.map((rule) => rule.windowEnd - now));
  return Math.max(1, Math.min(Number.isFinite(remaining) ? remaining : 1, 86_400));
}

function requireValidRules(rules: LimitRule[]): void {
  if (!Array.isArray(rules) || rules.length === 0) {
    throw new Error("At least one rate limit rule is required.");
  }
  rules.forEach(validateRule);
}

/** Deterministic, single-threaded equivalent used by offline tests. */
export class MemoryRateLimitStore implements RateLimitStore {
  private readonly entries = new Map<string, { count: number; expiry: number }>();
  readonly writes: string[] = [];

  constructor(private readonly clock: Clock) {}

  async consume(rules: LimitRule[]): Promise<ConsumeResult> {
    requireValidRules(rules);
    const now = this.clock.now();
    if (rules.some((rule) => rule.windowEnd <= now)) {
      throw new RateLimitStoreUnavailableError();
    }
    const prepared = rules.map((rule) => ({ rule, key: ruleKey(rule) }));
    for (const { key } of prepared) {
      const entry = this.entries.get(key);
      if (entry !== undefined && entry.expiry <= now) this.entries.delete(key);
    }
    if (prepared.some(({ rule, key }) => (this.entries.get(key)?.count ?? 0) >= rule.limit)) {
      return { allowed: false, retryAfterSeconds: retryAfter(rules, now) };
    }
    for (const { rule, key } of prepared) {
      const entry = this.entries.get(key) ?? { count: 0, expiry: rule.windowEnd };
      this.entries.set(key, { count: entry.count + 1, expiry: rule.windowEnd });
      this.writes.push(key);
    }
    return { allowed: true, retryAfterSeconds: 0 };
  }

  /** Test-only peek; key names are pseudonymous. */
  peek(key: string): { count: number; expiry: number } | undefined {
    return this.entries.get(key);
  }
}

/** Minimal seam for Redis EVAL; the real client and fakes both satisfy it. */
export interface RedisEvalClient {
  eval(
    script: string,
    options: { keys: string[]; arguments: Array<string | number> },
  ): Promise<unknown>;
}

/** Check all limits first, then increment all keys only if every check passed. */
export const ATOMIC_CONSUME_LUA = `
local now = tonumber(ARGV[1])
for i, key in ipairs(KEYS) do
  local limit = tonumber(ARGV[2 + (i - 1) * 2])
  local count = tonumber(redis.call('GET', key) or '0')
  if count >= limit then
    return {0}
  end
end
for i, key in ipairs(KEYS) do
  local limit = tonumber(ARGV[2 + (i - 1) * 2])
  local ttl = tonumber(ARGV[3 + (i - 1) * 2])
  redis.call('INCR', key)
  redis.call('EXPIRE', key, ttl)
end
return {1}
`;

export class RedisRateLimitStore implements RateLimitStore {
  constructor(
    private readonly clientProvider: () => Promise<RedisEvalClient>,
    private readonly clock: Clock,
  ) {}

  async consume(rules: LimitRule[]): Promise<ConsumeResult> {
    requireValidRules(rules);
    const now = this.clock.now();
    if (rules.some((rule) => rule.windowEnd <= now)) {
      throw new RateLimitStoreUnavailableError();
    }
    const args: Array<string | number> = [now];
    for (const rule of rules) {
      args.push(rule.limit, rule.windowEnd - now);
    }
    try {
      const client = await this.clientProvider();
      const result = await client.eval(ATOMIC_CONSUME_LUA, {
        keys: rules.map(ruleKey),
        arguments: args,
      });
      const allowed = Array.isArray(result) && result[0] === 1;
      return {
        allowed,
        retryAfterSeconds: allowed ? 0 : retryAfter(rules, now),
      };
    } catch {
      throw new RateLimitStoreUnavailableError();
    }
  }
}

/** Lazily connects a real Redis client; importing this module needs no Redis. */
export function createRedisRateLimitClient(url: string): Promise<RedisEvalClient> {
  const client = createClient({ url });
  return client
    .connect()
    .then(() => client as unknown as RedisEvalClient)
    .catch(() => {
      throw new RateLimitStoreUnavailableError();
    });
}

export function globalBucket(): string {
  return GLOBAL_BUCKET;
}
