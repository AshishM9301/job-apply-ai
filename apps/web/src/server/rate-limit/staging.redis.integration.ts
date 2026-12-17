/**
 * T-024B1 isolated real-Redis staging integration suite.
 *
 * Run against an invocation-created Redis 7.2 on an internal Docker network
 * with persistence disabled (synthetic data only), using Node 22 with the
 * local loader:
 *
 *   APPLYSMART_TEST_REDIS_URL=redis://redis:6379/0 node \
 *     --experimental-transform-types --loader ./redis-loader.mjs \
 *     staging.redis.integration.ts
 */

import assert from "node:assert/strict";
import { createClient, type RedisClientType } from "redis";
import { parseServerEnv } from "../config/env";
import type { Clock } from "../session/types";
import { StagingUnavailableError } from "./errors";
import {
  STAGING_PURGE_MAX_ITERATIONS,
  STAGING_PURGE_MAX_KEYS,
  RedisStagingStore,
  invalidateStaging,
  stageAdmission,
} from "./staging";

const REDIS_URL = process.env.APPLYSMART_TEST_REDIS_URL;
if (REDIS_URL === undefined || REDIS_URL.length === 0) {
  throw new Error("APPLYSMART_TEST_REDIS_URL is required");
}

class FixedClock implements Clock {
  constructor(public seconds: number) {}
  now(): number {
    return this.seconds;
  }
}

const env = parseServerEnv({
  APPLYSMART_APP_ENV: "development",
  APPLYSMART_RATE_LIMIT_SESSION_DAILY: "2",
  APPLYSMART_RATE_LIMIT_IP_DAILY: "3",
  APPLYSMART_RATE_LIMIT_GLOBAL_DAILY: "10",
});

const sessionId = "A".repeat(43);
const binding = "a".repeat(64);
const otherBinding = "b".repeat(64);
const ipBucket = "c".repeat(64);
const digest = "d".repeat(64);
const input = {
  sessionId,
  binding,
  ipBucket,
  tool: "resume_analyzer",
  idempotencyKey: "synthetic_redis_key_1",
  digest,
};
const MIDDAY = Math.floor(Date.UTC(2026, 5, 15, 12, 0, 0) / 1000);

async function seedSession(client: RedisClientType, sid = sessionId): Promise<void> {
  await client.hSet(`sess:${sid}`, {
    created: String(MIDDAY - 100),
    lastSeen: String(MIDDAY),
    absoluteExpiry: String(MIDDAY + 86_400),
  });
  await client.expire(`sess:${sid}`, 3600);
}

async function keys(client: RedisClientType, pattern: string): Promise<string[]> {
  return (await client.keys(pattern)).sort();
}

async function withRedis(run: (client: RedisClientType, store: RedisStagingStore) => Promise<void>) {
  const client = createClient({ url: REDIS_URL });
  await client.connect();
  const store = new RedisStagingStore(REDIS_URL as string);
  try {
    await client.flushDb();
    await run(client, store);
  } finally {
    await store.close();
    await client.quit();
  }
}

const tests: Array<[string, (client: RedisClientType, store: RedisStagingStore) => Promise<void>]> = [
  [
    "atomically writes descriptor and index with TTLs and charges no counter",
    async (client, store) => {
      await seedSession(client);
      const clock = new FixedClock(MIDDAY);
      const staged = await stageAdmission(store, env, clock, input);
      assert.match(staged.handle, /^hdl_[0-9a-f]{64}$/);
      assert.equal(staged.expiresAt, clock.now() + 60);

      const descriptorKey = `admit:${staged.handle}`;
      const indexKey = `admit:idx:${binding}`;
      const raw = await client.get(descriptorKey);
      assert.ok(raw !== null);
      const descriptor = JSON.parse(raw) as {
        binding: string;
        digest: string;
        idempotencyKey: string;
        tool: string;
        windowStart: number;
        windowEnd: number;
        rules: Array<{ key: string; limit: number }>;
      };
      assert.equal(descriptor.binding, binding);
      assert.equal(descriptor.digest, digest);
      assert.equal(descriptor.idempotencyKey, input.idempotencyKey);
      assert.equal(descriptor.tool, input.tool);
      assert.equal(descriptor.windowEnd, descriptor.windowStart + 86_400);
      assert.deepEqual(
        descriptor.rules.map((rule) => rule.key),
        [
          `rl:session-daily:${binding}:${descriptor.windowStart}`,
          `rl:ip-daily:${ipBucket}:${descriptor.windowStart}`,
          `rl:global-daily:${"0".repeat(64)}:${descriptor.windowStart}`,
        ],
      );
      assert.deepEqual(
        descriptor.rules.map((rule) => rule.limit),
        [2, 3, 10],
      );
      assert.ok(!raw.includes("SYNTHETIC_RAW_IP"));

      assert.deepEqual(await client.sMembers(indexKey), [descriptorKey]);
      const descriptorTtl = await client.ttl(descriptorKey);
      const indexTtl = await client.ttl(indexKey);
      assert.ok(descriptorTtl > 0 && descriptorTtl <= 60);
      assert.ok(indexTtl >= descriptorTtl && indexTtl <= 60);
      assert.ok((await client.ttl(`sess:${sessionId}`)) > 0);
      assert.deepEqual(await keys(client, "rl:*"), []);
      assert.deepEqual(await keys(client, "idem:*"), []);
      assert.equal(await client.exists("stream:jobs"), 0);
      assert.equal("get" in store, false);
      assert.equal(STAGING_PURGE_MAX_KEYS, 500);
      assert.equal(STAGING_PURGE_MAX_ITERATIONS, 50);
    },
  ],
  [
    "requires a live session hash and leaves no staged state on rejection",
    (client, store) => {
      const clock = new FixedClock(MIDDAY);
      return (async () => {
        await assert.rejects(
          stageAdmission(store, env, clock, input),
          (error: unknown) => error instanceof StagingUnavailableError,
        );
        assert.deepEqual(await keys(client, "admit:*"), []);
        await client.set(`sess:${sessionId}`, "not-a-hash");
        await assert.rejects(
          stageAdmission(store, env, clock, input),
          (error: unknown) => error instanceof StagingUnavailableError,
        );
        assert.deepEqual(await keys(client, "admit:*"), []);
      })();
    },
  ],
  [
    "extends the index TTL consistently and expires descriptor with index",
    async (client, store) => {
      await seedSession(client);
      const nearMidnight = Math.floor(Date.UTC(2026, 5, 15, 23, 59, 50) / 1000);
      const first = await stageAdmission(store, env, new FixedClock(nearMidnight), input);
      const descriptorKey1 = `admit:${first.handle}`;
      const indexKey = `admit:idx:${binding}`;
      assert.equal(first.expiresAt, nearMidnight + 10);
      assert.ok((await client.ttl(descriptorKey1)) <= 10);
      assert.ok((await client.ttl(indexKey)) <= 10);

      const afterMidnight = nearMidnight + 10;
      const second = await stageAdmission(store, env, new FixedClock(afterMidnight), {
        ...input,
        idempotencyKey: "synthetic_redis_key_2",
      });
      const descriptorKey2 = `admit:${second.handle}`;
      assert.equal(second.expiresAt, afterMidnight + 60);
      const secondDescriptorTtl = await client.ttl(descriptorKey2);
      assert.ok(secondDescriptorTtl > 50);
      assert.ok((await client.ttl(indexKey)) >= secondDescriptorTtl - 1);
      assert.deepEqual(
        (await client.sMembers(indexKey)).sort(),
        [descriptorKey1, descriptorKey2].sort(),
      );

      const windowEnd = nearMidnight + 10;
      await client.flushDb();
      await seedSession(client);
      const expiring = await stageAdmission(store, env, new FixedClock(windowEnd - 1), {
        ...input,
        idempotencyKey: "synthetic_redis_key_3",
      });
      assert.equal(expiring.expiresAt, windowEnd);
      const expiringTtl = await client.ttl(`admit:${expiring.handle}`);
      assert.ok(expiringTtl > 0 && expiringTtl <= 1);
      await new Promise((resolve) => setTimeout(resolve, 1300));
      assert.equal(await client.exists(`admit:${expiring.handle}`), 0);
      assert.deepEqual(await invalidateStaging(store, binding), {
        deleted: 0,
        complete: true,
      });
    },
  ],
  [
    "purges bounded batches, reports partial completion, and retries cleanly",
    async (client, store) => {
      await seedSession(client);
      const clock = new FixedClock(MIDDAY);
      const staged = [];
      for (let index = 0; index < 5; index += 1) {
        staged.push(
          await stageAdmission(store, env, clock, {
            ...input,
            idempotencyKey: `synthetic_redis_batch_${index}`,
          }),
        );
      }
      assert.equal(staged.length, 5);
      const partial = await invalidateStaging(store, binding, {
        maxKeys: 2,
        maxIterations: 1,
      });
      assert.equal(partial.complete, false);
      assert.ok(partial.deleted <= 2 && partial.deleted >= 1);
      assert.equal(await client.exists(`admit:idx:${binding}`), 1);
      assert.equal((await keys(client, "admit:hdl_*")).length, 5 - partial.deleted);

      let final = partial;
      let iterations = 0;
      while (!final.complete && iterations < 10) {
        final = await invalidateStaging(store, binding, { maxKeys: 2, maxIterations: 1 });
        iterations += 1;
        if (!final.complete) {
          assert.ok(final.deleted >= 1);
        }
      }
      assert.equal(final.complete, true);
      assert.ok(iterations >= 1);
      assert.deepEqual(await keys(client, "admit:*"), []);
      assert.deepEqual(await invalidateStaging(store, binding), {
        deleted: 0,
        complete: true,
      });
    },
  ],
  [
    "isolates foreign bindings and rejects wrong-type index without deleting",
    async (client, store) => {
      await seedSession(client);
      const clock = new FixedClock(MIDDAY);
      const mine = await stageAdmission(store, env, clock, input);
      const foreign = await stageAdmission(store, env, clock, {
        ...input,
        binding: otherBinding,
        idempotencyKey: "synthetic_redis_foreign",
      });
      assert.deepEqual(await invalidateStaging(store, binding), {
        deleted: 1,
        complete: true,
      });
      assert.equal(await client.exists(`admit:${mine.handle}`), 0);
      assert.equal(await client.exists(`admit:${foreign.handle}`), 1);
      assert.deepEqual(await client.sMembers(`admit:idx:${otherBinding}`), [
        `admit:${foreign.handle}`,
      ]);

      await client.del(`admit:idx:${binding}`);
      await client.set(`admit:idx:${binding}`, "not-a-set");
      await assert.rejects(
        invalidateStaging(store, binding),
        (error: unknown) => error instanceof StagingUnavailableError,
      );
      assert.equal(await client.get(`admit:idx:${binding}`), "not-a-set");
      assert.equal(await client.exists(`admit:${foreign.handle}`), 1);
    },
  ],
  [
    "cannot let a stale stage resurrect staged work after session deletion and purge",
    async (client, store) => {
      await seedSession(client);
      const clock = new FixedClock(MIDDAY);
      const initial = await stageAdmission(store, env, clock, input);
      await client.del(`sess:${sessionId}`);
      await invalidateStaging(store, binding);
      assert.equal(await client.exists(`admit:${initial.handle}`), 0);
      await assert.rejects(
        stageAdmission(store, env, clock, {
          ...input,
          idempotencyKey: "synthetic_redis_stale",
        }),
        (error: unknown) => error instanceof StagingUnavailableError,
      );
      assert.deepEqual(await keys(client, "admit:*"), []);

      for (let round = 0; round < 8; round += 1) {
        await client.flushDb();
        await seedSession(client);
        const live = new FixedClock(MIDDAY);
        const raceStage = stageAdmission(store, env, live, {
          ...input,
          idempotencyKey: `synthetic_redis_race_${round}`,
        }).catch((error: unknown) => {
          assert.ok(error instanceof StagingUnavailableError);
          return null;
        });
        const raceDelete = (async () => {
          await new Promise((resolve) => setTimeout(resolve, round % 2 === 0 ? 0 : 5));
          await client.del(`sess:${sessionId}`);
          await invalidateStaging(store, binding);
        })();
        const [staged] = await Promise.all([raceStage, raceDelete]);
        if (staged !== null) {
          assert.equal(await client.exists(`admit:${staged.handle}`), 0);
        }
        assert.deepEqual(await keys(client, "admit:*"), []);
      }
    },
  ],
];

async function main(): Promise<void> {
  for (const [name, run] of tests) {
    await withRedis(async (client, store) => {
      await run(client, store);
    });
    process.stdout.write(`PASS ${name}\n`);
  }
  process.stdout.write(`TOTAL ${tests.length} passed\n`);
}

await main();
