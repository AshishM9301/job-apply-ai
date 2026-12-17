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
    options: { keys: string[]; arguments: string[] },
  ): Promise<unknown>;
}

/** Minimal connection handle owned by the rate limiter lifecycle. */
export interface RedisRateLimitNativeClient extends RedisEvalClient {
  readonly isOpen: boolean;
  connect(): Promise<unknown>;
  close(): Promise<unknown>;
  destroy(): void;
  on(event: "error", listener: (error: unknown) => void): unknown;
}

/** Process-owned limiter connection; explicitly close it at a runtime boundary. */
export interface RedisRateLimitConnection extends RedisEvalClient {
  close(): Promise<void>;
}

export type RedisRateLimitClientFactory = () => RedisRateLimitNativeClient;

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
    // node-redis accepts only string | Buffer EVAL arguments; numeric values
    // must be stringified before they cross the client boundary.
    const args: string[] = [String(now)];
    for (const rule of rules) {
      args.push(String(rule.limit), String(rule.windowEnd - now));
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

/**
 * One lazily connected Redis client owned by the limiter. Sequential and
 * concurrent callers share the connection; a failed initial connect is cleaned
 * up and retried on the next call. Every error is mapped to the value-free
 * unavailable error, and `close()` releases the owned connection.
 */
export class ManagedRedisRateLimitConnection implements RedisRateLimitConnection {
  private connectionPromise: Promise<RedisRateLimitNativeClient> | null = null;
  private activeClient: RedisRateLimitNativeClient | null = null;
  private closed = false;
  private closing: Promise<void> | null = null;

  constructor(private readonly factory: RedisRateLimitClientFactory) {}

  async eval(
    script: string,
    options: { keys: string[]; arguments: string[] },
  ): Promise<unknown> {
    let client: RedisRateLimitNativeClient | null = null;
    try {
      client = await this.client();
      if (this.closed || !client.isOpen) {
        if (!this.closed) await this.drop(client);
        throw new RateLimitStoreUnavailableError();
      }
      return await client.eval(script, options);
    } catch (error) {
      if (client !== null && !client.isOpen && this.activeClient === client) {
        await this.drop(client);
      }
      if (error instanceof RateLimitStoreUnavailableError) throw error;
      throw new RateLimitStoreUnavailableError();
    }
  }

  close(): Promise<void> {
    if (this.closing !== null) return this.closing;
    this.closed = true;
    const pending = this.connectionPromise;
    const active = this.activeClient;
    this.connectionPromise = null;
    this.activeClient = null;
    this.closing = (async () => {
      if (pending !== null) {
        try {
          const client = await pending;
          await this.dispose(client);
        } catch {
          // Failed connects are already disposed; teardown stays caller-safe.
        }
      } else if (active !== null) {
        await this.dispose(active);
      }
    })();
    return this.closing;
  }

  private async client(): Promise<RedisRateLimitNativeClient> {
    if (this.closed) throw new RateLimitStoreUnavailableError();
    if (this.connectionPromise !== null) return this.connectionPromise;
    let client: RedisRateLimitNativeClient;
    try {
      client = this.factory();
    } catch {
      throw new RateLimitStoreUnavailableError();
    }
    try {
      // Consume background socket errors safely; driver text is never logged.
      client.on("error", () => {});
    } catch {
      await this.dispose(client);
      throw new RateLimitStoreUnavailableError();
    }
    const pending = this.connect(client).catch(() => {
      this.connectionPromise = null;
      this.activeClient = null;
      throw new RateLimitStoreUnavailableError();
    });
    this.connectionPromise = pending;
    return pending;
  }

  private async connect(
    client: RedisRateLimitNativeClient,
  ): Promise<RedisRateLimitNativeClient> {
    try {
      await client.connect();
    } catch {
      await this.dispose(client);
      throw new RateLimitStoreUnavailableError();
    }
    if (this.closed) {
      await this.dispose(client);
      throw new RateLimitStoreUnavailableError();
    }
    this.activeClient = client;
    return client;
  }

  private async drop(client: RedisRateLimitNativeClient): Promise<void> {
    if (this.activeClient === client) {
      this.activeClient = null;
      this.connectionPromise = null;
    }
    await this.dispose(client);
  }

  private async dispose(client: RedisRateLimitNativeClient): Promise<void> {
    let closedCleanly = false;
    try {
      if (client.isOpen) {
        await client.close();
        closedCleanly = true;
      }
    } catch {
      // Fall through to destroy; teardown errors never escape.
    }
    if (!closedCleanly) {
      try {
        client.destroy();
      } catch {
        // Best effort only.
      }
    }
  }
}

function createNativeRateLimitClient(url: string): RedisRateLimitNativeClient {
  return createClient({
    url,
    // Fail closed instead of queueing commands while disconnected. A closed
    // connection rejects the current consume; the next consume reconnects.
    disableOfflineQueue: true,
    socket: { reconnectStrategy: false },
  }) as unknown as RedisRateLimitNativeClient;
}

/** Create a new managed connection; no I/O happens until the first consume. */
export function createRedisRateLimitConnection(url: string): ManagedRedisRateLimitConnection {
  return new ManagedRedisRateLimitConnection(() => createNativeRateLimitClient(url));
}

let sharedConnection: ManagedRedisRateLimitConnection | null = null;
let sharedUrl: string | null = null;

/**
 * Process-wide lazy connection shared by all request contexts. If the resolved
 * URL changes (tests or a hot reload), the previous owned connection is closed
 * so at most one limiter connection is retained.
 */
export function getSharedRedisRateLimitConnection(url: string): RedisRateLimitConnection {
  if (sharedConnection === null || sharedUrl !== url) {
    const previous = sharedConnection;
    sharedConnection = createRedisRateLimitConnection(url);
    sharedUrl = url;
    if (previous !== null) void previous.close();
  }
  return sharedConnection;
}

/** Close and forget the process-wide connection (runtime shutdown/tests). */
export async function closeSharedRedisRateLimitConnection(): Promise<void> {
  const current = sharedConnection;
  sharedConnection = null;
  sharedUrl = null;
  if (current !== null) await current.close();
}

export function globalBucket(): string {
  return GLOBAL_BUCKET;
}
