/**
 * T-024D isolated real-Redis limiter lifecycle integration suite.
 *
 * Run against an invocation-created Redis 7.2 on an internal Docker network
 * with persistence disabled (synthetic data only), using Node 22 with the
 * local loader:
 *
 *   APPLYSMART_TEST_REDIS_URL=redis://redis:6379/0 node \
 *     --experimental-transform-types --loader ./redis-loader.mjs \
 *     src/server/rate-limit/limiter.redis.integration.ts
 */

import assert from "node:assert/strict";
import { createClient, type RedisClientType } from "redis";
import {
  RedisRateLimitStore,
  closeSharedRedisRateLimitConnection,
  createRedisRateLimitConnection,
  getSharedRedisRateLimitConnection,
  type LimitRule,
} from "./limiter";

const REDIS_URL = process.env.APPLYSMART_TEST_REDIS_URL;
if (REDIS_URL === undefined || REDIS_URL.length === 0) {
  throw new Error("APPLYSMART_TEST_REDIS_URL is required");
}

class FixedClock {
  constructor(public seconds: number) {}
  now(): number {
    return this.seconds;
  }
}

const clock = new FixedClock(1_700_000_000);
const bucket = "f".repeat(64);

function rule(limit = 1000): LimitRule {
  return {
    scope: "ip-request",
    bucket,
    limit,
    windowStart: clock.now(),
    windowEnd: clock.now() + 60,
  };
}

async function connectedClients(client: RedisClientType): Promise<number> {
  const raw = await client.sendCommand(["INFO", "clients"]);
  const text = typeof raw === "string" ? raw : String(raw);
  const match = /^connected_clients:(\d+)/m.exec(text);
  if (match?.[1] === undefined) throw new Error("missing connected_clients");
  return Number(match[1]);
}

async function withRedis(run: (observer: RedisClientType) => Promise<void>) {
  const observer = createClient({ url: REDIS_URL });
  await observer.connect();
  try {
    await observer.flushDb();
    await closeSharedRedisRateLimitConnection();
    await run(observer);
  } finally {
    await closeSharedRedisRateLimitConnection();
    await observer.flushDb();
    await observer.quit();
  }
}

const tests: Array<[string, (observer: RedisClientType) => Promise<void>]> = [
  [
    "reuses one connection across sequential and concurrent consumes and closes it",
    async (observer) => {
      const base = await connectedClients(observer);
      const shared = getSharedRedisRateLimitConnection(REDIS_URL);
      assert.equal(getSharedRedisRateLimitConnection(REDIS_URL), shared);
      const requestOne = new RedisRateLimitStore(async () => shared, clock);
      const requestTwo = new RedisRateLimitStore(async () => shared, clock);
      const one = rule();

      for (let index = 0; index < 10; index += 1) {
        assert.equal((await requestOne.consume([one])).allowed, true);
      }
      assert.equal(await connectedClients(observer), base + 1);

      const results = await Promise.all(
        Array.from({ length: 20 }, () => requestTwo.consume([one])),
      );
      assert.equal(results.every((result) => result.allowed), true);
      assert.equal(await connectedClients(observer), base + 1);
      assert.equal(await observer.get(`rl:ip-request:${bucket}:${clock.now()}`), "30");

      await closeSharedRedisRateLimitConnection();
      assert.equal(await connectedClients(observer), base);

      await assert.rejects(
        requestOne.consume([one]),
        (error: unknown) =>
          error instanceof Error &&
          error.name === "RateLimitStoreUnavailableError" &&
          error.message === "Rate limit storage is temporarily unavailable." &&
          !error.message.includes("redis://"),
      );
      assert.equal(await connectedClients(observer), base);
    },
  ],
  [
    "fails closed on an unavailable Redis, recovers via a fresh shared connection, and cleans up",
    async (observer) => {
      const base = await connectedClients(observer);
      const unavailable = createRedisRateLimitConnection("redis://redis:6399/0");
      const failing = new RedisRateLimitStore(async () => unavailable, clock);
      const one = rule();

      await assert.rejects(
        failing.consume([one]),
        (error: unknown) =>
          error instanceof Error &&
          error.name === "RateLimitStoreUnavailableError" &&
          error.message === "Rate limit storage is temporarily unavailable." &&
          !error.message.includes("redis://") &&
          !error.message.includes("redis"),
      );
      assert.equal(await connectedClients(observer), base);
      await unavailable.close();

      const shared = getSharedRedisRateLimitConnection(REDIS_URL);
      const recovered = new RedisRateLimitStore(async () => shared, clock);
      assert.equal((await recovered.consume([one])).allowed, true);
      assert.equal(await connectedClients(observer), base + 1);

      await closeSharedRedisRateLimitConnection();
      assert.equal(await connectedClients(observer), base);
    },
  ],
];

async function main(): Promise<void> {
  for (const [name, run] of tests) {
    await withRedis(run);
    process.stdout.write(`PASS ${name}\n`);
  }
  process.stdout.write(`TOTAL ${tests.length} passed\n`);
}

await main();
