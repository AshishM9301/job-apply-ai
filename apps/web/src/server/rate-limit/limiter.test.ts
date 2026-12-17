import { describe, expect, it } from "vitest";
import type { Clock } from "@/server/session/types";
import {
  ATOMIC_CONSUME_LUA,
  ManagedRedisRateLimitConnection,
  MemoryRateLimitStore,
  RateLimitStoreUnavailableError,
  RedisRateLimitStore,
  closeSharedRedisRateLimitConnection,
  getSharedRedisRateLimitConnection,
  type LimitRule,
  type RedisEvalClient,
  type RedisRateLimitConnection,
  type RedisRateLimitNativeClient,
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
  readonly seenArguments: unknown[][] = [];
  private readonly counts = new Map<string, { count: number; expiry: number }>();

  async eval(
    script: string,
    options: { keys: string[]; arguments: string[] },
  ): Promise<unknown> {
    if (script !== ATOMIC_CONSUME_LUA) throw new Error("unexpected script");
    this.seenArguments.push([...options.arguments]);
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
    expect(client.seenArguments).toHaveLength(3);
    expect(
      client.seenArguments.every(
        (args) => args.length === 3 && args.every((arg) => typeof arg === "string"),
      ),
    ).toBe(true);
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

class FakeNativeRedisClient implements RedisRateLimitNativeClient {
  isOpen = false;
  connectCalls = 0;
  evalCalls = 0;
  closeCalls = 0;
  destroyCalls = 0;
  errorListeners = 0;
  failConnect: Error | null = null;
  evalError: Error | null = null;
  connectGate: Promise<void> | null = null;

  on(): unknown {
    this.errorListeners += 1;
    return this;
  }

  async connect(): Promise<unknown> {
    this.connectCalls += 1;
    if (this.connectGate !== null) await this.connectGate;
    if (this.failConnect !== null) throw this.failConnect;
    this.isOpen = true;
    return this;
  }

  async eval(script: string): Promise<unknown> {
    this.evalCalls += 1;
    if (!this.isOpen) throw new Error("socket closed");
    if (this.evalError !== null) throw this.evalError;
    if (script !== ATOMIC_CONSUME_LUA) throw new Error("unexpected script");
    return [1];
  }

  async close(): Promise<void> {
    this.closeCalls += 1;
    this.isOpen = false;
  }

  destroy(): void {
    this.destroyCalls += 1;
    this.isOpen = false;
  }
}

describe("managed Redis limiter connection lifecycle", () => {
  function storeFor(connection: RedisRateLimitConnection, clock: FakeClock) {
    return new RedisRateLimitStore(async () => connection, clock);
  }

  it("reuses one connected client sequentially and closes it", async () => {
    const clock = new FakeClock();
    const clients: FakeNativeRedisClient[] = [];
    const manager = new ManagedRedisRateLimitConnection(() => {
      const client = new FakeNativeRedisClient();
      clients.push(client);
      return client;
    });
    const store = storeFor(manager, clock);
    const one = rule("ip-request", bucketA, 1000, clock.now());

    for (let index = 0; index < 3; index += 1) {
      expect((await store.consume([one])).allowed).toBe(true);
    }
    expect(clients).toHaveLength(1);
    expect(clients[0]!.connectCalls).toBe(1);
    expect(clients[0]!.evalCalls).toBe(3);
    expect(clients[0]!.errorListeners).toBe(1);

    await manager.close();
    expect(clients[0]!.closeCalls).toBe(1);
    expect(clients[0]!.destroyCalls).toBe(0);
    await expect(store.consume([one])).rejects.toBeInstanceOf(RateLimitStoreUnavailableError);
    expect(clients).toHaveLength(1);
    expect(clients[0]!.evalCalls).toBe(3);
  });

  it("deduplicates concurrent initial connections", async () => {
    const clock = new FakeClock();
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const clients: FakeNativeRedisClient[] = [];
    const manager = new ManagedRedisRateLimitConnection(() => {
      const client = new FakeNativeRedisClient();
      client.connectGate = gate;
      clients.push(client);
      return client;
    });
    const store = storeFor(manager, clock);
    const one = rule("ip-request", bucketA, 1000, clock.now());
    const pending = Array.from({ length: 8 }, () => store.consume([one]));

    await Promise.resolve();
    await Promise.resolve();
    expect(clients).toHaveLength(1);
    expect(clients[0]!.connectCalls).toBe(1);

    release();
    const results = await Promise.all(pending);
    expect(results.every((result) => result.allowed)).toBe(true);
    expect(clients).toHaveLength(1);
    expect(clients[0]!.evalCalls).toBe(8);
    await manager.close();
  });

  it("cleans up a failed initial connect and recovers on the next consume", async () => {
    const clock = new FakeClock();
    const clients: FakeNativeRedisClient[] = [];
    let first = true;
    const manager = new ManagedRedisRateLimitConnection(() => {
      const client = new FakeNativeRedisClient();
      if (first) {
        first = false;
        client.failConnect = new Error(
          `driver failure raw-secret secret-host:6379/0 bucket=${bucketA}`,
        );
      }
      clients.push(client);
      return client;
    });
    const store = storeFor(manager, clock);
    const one = rule("ip-request", bucketA, 1000, clock.now());

    let failure: unknown;
    try {
      await store.consume([one]);
    } catch (error) {
      failure = error;
    }
    expect(failure).toBeInstanceOf(RateLimitStoreUnavailableError);
    const message = (failure as Error).message;
    expect(message).not.toContain("driver failure");
    expect(message).not.toContain("raw-secret");
    expect(message).not.toContain("secret-host");
    expect(message).not.toContain(bucketA);
    expect(clients).toHaveLength(1);
    expect(clients[0]!.connectCalls).toBe(1);
    expect(clients[0]!.destroyCalls).toBe(1);

    expect((await store.consume([one])).allowed).toBe(true);
    expect(clients).toHaveLength(2);
    expect(clients[1]!.connectCalls).toBe(1);
    expect(clients[1]!.evalCalls).toBe(1);
    await manager.close();
    expect(clients[1]!.closeCalls).toBe(1);
  });

  it("fails closed when the owned connection is closed and reconnects on the next consume", async () => {
    const clock = new FakeClock();
    const clients: FakeNativeRedisClient[] = [];
    const manager = new ManagedRedisRateLimitConnection(() => {
      const client = new FakeNativeRedisClient();
      clients.push(client);
      return client;
    });
    const store = storeFor(manager, clock);
    const one = rule("ip-request", bucketA, 1000, clock.now());
    await expect(store.consume([one])).resolves.toMatchObject({ allowed: true });

    clients[0]!.isOpen = false;
    await expect(store.consume([one])).rejects.toMatchObject({
      name: "RateLimitStoreUnavailableError",
      message: "Rate limit storage is temporarily unavailable.",
    });
    expect(clients[0]!.destroyCalls).toBe(1);

    await expect(store.consume([one])).resolves.toMatchObject({ allowed: true });
    expect(clients).toHaveLength(2);
    expect(clients[1]!.connectCalls).toBe(1);
    await manager.close();
  });

  it("maps an unavailable command failure to a redacted error without new connections", async () => {
    const clock = new FakeClock();
    const clients: FakeNativeRedisClient[] = [];
    const manager = new ManagedRedisRateLimitConnection(() => {
      const client = new FakeNativeRedisClient();
      client.evalError = new Error(
        `driver failure raw-secret secret-host:6379/0 bucket=${bucketA}`,
      );
      clients.push(client);
      return client;
    });
    const store = storeFor(manager, clock);
    const one = rule("ip-request", bucketA, 1000, clock.now());

    for (let attempt = 0; attempt < 2; attempt += 1) {
      let failure: unknown;
      try {
        await store.consume([one]);
      } catch (error) {
        failure = error;
      }
      expect(failure).toBeInstanceOf(RateLimitStoreUnavailableError);
      const message = (failure as Error).message;
      expect(message).not.toContain("driver failure");
      expect(message).not.toContain("raw-secret");
      expect(message).not.toContain("secret-host");
      expect(message).not.toContain(bucketA);
    }
    expect(clients).toHaveLength(1);
    expect(clients[0]!.connectCalls).toBe(1);
    expect(clients[0]!.evalCalls).toBe(2);
    await manager.close();
  });
});

describe("process-wide shared limiter connection", () => {
  it("shares one connection per URL and forgets it after close", async () => {
    await closeSharedRedisRateLimitConnection();
    try {
      const first = getSharedRedisRateLimitConnection("redis://127.0.0.1:6399/0");
      const same = getSharedRedisRateLimitConnection("redis://127.0.0.1:6399/0");
      expect(same).toBe(first);

      const changed = getSharedRedisRateLimitConnection("redis://127.0.0.1:6398/0");
      expect(changed).not.toBe(first);
      await closeSharedRedisRateLimitConnection();
      const fresh = getSharedRedisRateLimitConnection("redis://127.0.0.1:6398/0");
      expect(fresh).not.toBe(changed);
    } finally {
      await closeSharedRedisRateLimitConnection();
    }
  });
});
