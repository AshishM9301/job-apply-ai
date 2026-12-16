import { describe, expect, it } from "vitest";
import type { Clock } from "@/server/session/types";
import {
  ATOMIC_CONSUME_LUA,
  MemoryRateLimitStore,
  RateLimitStoreUnavailableError,
  RedisRateLimitStore,
  type LimitRule,
  type RedisEvalClient,
  globalBucket,
  ruleKey,
  validateRule,
} from "./limiter";

class FakeClock implements Clock {
  constructor(public seconds = 1_700_000_000) {}
  now(): number {
    return this.seconds;
  }
  advance(seconds: number): void {
    this.seconds += seconds;
  }
}

const bucketA = "a".repeat(64);
const bucketB = "b".repeat(64);

function rule(scope: LimitRule["scope"], bucket: string, limit: number, now: number): LimitRule {
  return { scope, bucket, limit, windowStart: now, windowEnd: now + 60 };
}

class FakeRedisEvalClient implements RedisEvalClient {
  readonly writes: string[] = [];
  private readonly counts = new Map<string, { count: number; expiry: number }>();

  async eval(
    script: string,
    options: { keys: string[]; arguments: Array<string | number> },
  ): Promise<unknown> {
    if (script !== ATOMIC_CONSUME_LUA) throw new Error("unexpected script");
    const now = Number(options.arguments[0]);
    const parsed = options.keys.map((key, index) => ({
      key,
      limit: Number(options.arguments[1 + index * 2]),
      ttl: Number(options.arguments[2 + index * 2]),
    }));
    for (const entry of parsed) {
      const stored = this.counts.get(entry.key);
      if (stored !== undefined && stored.expiry <= now) this.counts.delete(entry.key);
      if ((this.counts.get(entry.key)?.count ?? 0) >= entry.limit) return [0];
    }
    for (const entry of parsed) {
      const stored = this.counts.get(entry.key) ?? { count: 0, expiry: now + entry.ttl };
      this.counts.set(entry.key, { count: stored.count + 1, expiry: now + entry.ttl });
      this.writes.push(entry.key);
    }
    return [1];
  }

  peek(key: string): { count: number; expiry: number } | undefined {
    return this.counts.get(key);
  }
}

describe("rule validation and key format", () => {
  it("builds only allowlisted, pseudonymous, bounded keys", () => {
    const now = 1_700_000_000;
    expect(ruleKey(rule("ip-request", bucketA, 3, now))).toBe(
      `rl:ip-request:${bucketA}:${now}`,
    );
    expect(globalBucket()).toBe("0".repeat(64));
    expect(() => validateRule(rule("other" as LimitRule["scope"], bucketA, 1, now))).toThrow();
    expect(() => validateRule(rule("ip-request", "not-hex", 1, now))).toThrow();
    expect(() => validateRule({ ...rule("ip-request", bucketA, 1, now), windowEnd: now })).toThrow();
    expect(() => validateRule({ ...rule("ip-request", bucketA, 0, now) })).toThrow();
  });
});

describe("deterministic memory store", () => {
  it("allows exactly the limit, then rejects with a bounded retry hint and expires", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    const one = rule("ip-request", bucketA, 2, clock.now());
    expect((await store.consume([one])).allowed).toBe(true);
    expect((await store.consume([one])).allowed).toBe(true);
    const denied = await store.consume([one]);
    expect(denied.allowed).toBe(false);
    expect(denied.retryAfterSeconds).toBeGreaterThan(0);
    expect(denied.retryAfterSeconds).toBeLessThanOrEqual(60);
    expect(store.writes).toHaveLength(2);

    clock.advance(61);
    const later = rule("ip-request", bucketA, 2, clock.now());
    expect((await store.consume([later])).allowed).toBe(true);
  });

  it("is atomic all-or-none across rules", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    const exhausted = rule("session-daily", bucketA, 1, clock.now());
    const other = rule("ip-daily", bucketB, 5, clock.now());
    await store.consume([exhausted]);
    const denied = await store.consume([exhausted, other]);
    expect(denied.allowed).toBe(false);
    expect(store.peek(ruleKey(other))).toBeUndefined();

    const freshBucket = "c".repeat(64);
    const freshA = rule("session-daily", freshBucket, 3, clock.now());
    const result = await store.consume([freshA, other]);
    expect(result.allowed).toBe(true);
    expect(store.peek(ruleKey(freshA))?.count).toBe(1);
    expect(store.peek(ruleKey(other))?.count).toBe(1);
  });

  it("allows exactly the remaining capacity under concurrent consumes", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    const one = rule("ip-request", bucketA, 5, clock.now());
    const results = await Promise.all(
      Array.from({ length: 12 }, () => store.consume([one])),
    );
    expect(results.filter((result) => result.allowed)).toHaveLength(5);
    expect(results.filter((result) => !result.allowed)).toHaveLength(7);
  });

  it("fails closed for a non-positive window", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    const stale = {
      ...rule("ip-request", bucketA, 5, clock.now() - 120),
      windowEnd: clock.now() - 60,
    };
    await expect(store.consume([stale])).rejects.toBeInstanceOf(
      RateLimitStoreUnavailableError,
    );
  });
});

describe("Redis EVAL store with injected client", () => {
  it("uses the atomic script and matches in-memory semantics", async () => {
    const clock = new FakeClock();
    const client = new FakeRedisEvalClient();
    const store = new RedisRateLimitStore(async () => client, clock);
    const one = rule("ip-request", bucketA, 2, clock.now());
    expect((await store.consume([one])).allowed).toBe(true);
    expect((await store.consume([one])).allowed).toBe(true);
    expect((await store.consume([one])).allowed).toBe(false);
    expect(client.writes).toHaveLength(2);
    expect(client.peek(ruleKey(one))?.expiry).toBe(clock.now() + 60);
  });

  it("allows exactly the remaining capacity under concurrent consumes", async () => {
    const clock = new FakeClock();
    const client = new FakeRedisEvalClient();
    const store = new RedisRateLimitStore(async () => client, clock);
    const one = rule("ip-request", bucketA, 4, clock.now());
    const results = await Promise.all(
      Array.from({ length: 10 }, () => store.consume([one])),
    );
    expect(results.filter((result) => result.allowed)).toHaveLength(4);
  });

  it("maps client failure to a safe unavailable error without leaking details", async () => {
    const clock = new FakeClock();
    const store = new RedisRateLimitStore(async () => {
      throw new Error("redis://secret-host/raw-key leak");
    }, clock);
    await expect(store.consume([rule("ip-request", bucketA, 2, clock.now())])).rejects.toMatchObject({
      name: "RateLimitStoreUnavailableError",
    });
    try {
      await store.consume([rule("ip-request", bucketA, 2, clock.now())]);
    } catch (error) {
      expect((error as Error).message).not.toContain("redis://");
      expect((error as Error).message).not.toContain("raw-key");
      expect((error as Error).message).not.toContain(bucketA);
    }
  });
});
