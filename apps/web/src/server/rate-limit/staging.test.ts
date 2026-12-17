import { describe, expect, it } from "vitest";
import { parseServerEnv } from "@/server/config/env";
import type { Clock } from "@/server/session/types";
import { StagingUnavailableError } from "./errors";
import { ruleKey } from "./limiter";
import {
  MemoryStagingStore,
  invalidateStaging,
  stageAdmission,
} from "./staging";

class FakeClock implements Clock {
  constructor(public seconds = 1_700_000_000) {}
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
const ipBucket = "b".repeat(64);
const digest = "c".repeat(64);
const input = {
  sessionId,
  binding,
  ipBucket,
  tool: "resume_analyzer",
  idempotencyKey: "synthetic_key_1",
  digest,
};

function makeStore(clock: FakeClock, withSession = true): MemoryStagingStore {
  const store = new MemoryStagingStore(clock);
  if (withSession) store.startSession(sessionId);
  return store;
}

describe("server-only admission staging (D-046)", () => {
  it("stages three daily rules without charging a counter", async () => {
    const clock = new FakeClock();
    const store = makeStore(clock);
    const staged = await stageAdmission(store, env, clock, input);
    expect(staged.handle).toMatch(/^hdl_[0-9a-f]{64}$/);
    expect(staged.expiresAt).toBeLessThanOrEqual(clock.now() + 60);

    const descriptor = store.descriptorForTest(staged.handle);
    expect(descriptor).not.toBeNull();
    expect(descriptor?.rules.map((rule) => rule.key)).toEqual([
      ruleKey({
        scope: "session-daily",
        bucket: binding,
        limit: 2,
        windowStart: descriptor!.windowStart,
        windowEnd: descriptor!.windowEnd,
      }),
      expect.stringContaining(`ip-daily:${ipBucket}:`),
      expect.stringContaining(
        "global-daily:0000000000000000000000000000000000000000000000000000000000000000:",
      ),
    ]);
    expect(descriptor?.binding).toBe(binding);
    expect(descriptor?.digest).toBe(digest);
    expect(descriptor?.idempotencyKey).toBe(input.idempotencyKey);
    expect(descriptor?.tool).toBe(input.tool);
    expect(JSON.stringify(descriptor)).not.toContain("SYNTHETIC_RAW_IP");
    // No rule counter is charged during staging and index TTL covers the descriptor.
    expect(store.ttl(`rl:session-daily:${binding}:${descriptor!.windowStart}`)).toBeNull();
    expect(store.ttl(`admit:${staged.handle}`)).toBeGreaterThan(0);
    expect(store.ttl(`admit:idx:${binding}`)).toBeGreaterThanOrEqual(
      store.ttl(`admit:${staged.handle}`) ?? 0,
    );
  });

  it("expires a handle and its index at the earliest of 60 seconds or window end", async () => {
    const clock = new FakeClock(Math.floor(Date.UTC(2026, 0, 1, 23, 59, 50) / 1000));
    const store = makeStore(clock);
    const staged = await stageAdmission(store, env, clock, input);
    expect(staged.expiresAt - clock.now()).toBeLessThanOrEqual(10);
    const descriptorTtl = store.ttl(`admit:${staged.handle}`);
    const indexTtl = store.ttl(`admit:idx:${binding}`);
    expect(descriptorTtl).toBe(10);
    expect(indexTtl).toBeGreaterThanOrEqual(10);
    clock.seconds += 11;
    expect(store.descriptorForTest(staged.handle)).toBeNull();
    expect(await invalidateStaging(store, binding)).toEqual({ deleted: 0, complete: true });
  });

  it("keeps index TTL consistent when descriptors expire at different times", async () => {
    const clock = new FakeClock(Math.floor(Date.UTC(2026, 0, 1, 23, 59, 20) / 1000));
    const store = makeStore(clock);
    const first = await stageAdmission(store, env, clock, input);
    const firstIndexTtl = store.ttl(`admit:idx:${binding}`)!;
    clock.seconds += 5;
    const second = await stageAdmission(store, env, clock, {
      ...input,
      idempotencyKey: "synthetic_key_2",
    });
    const secondTtl = store.ttl(`admit:${second.handle}`)!;
    expect(store.ttl(`admit:${first.handle}`)).toBe(35);
    expect(secondTtl).toBe(35);
    expect(firstIndexTtl).toBe(40);
    expect(store.ttl(`admit:idx:${binding}`)).toBeGreaterThanOrEqual(secondTtl);
  });

  it("rejects invalid binding, digest, tool, key, bucket, and session", async () => {
    const clock = new FakeClock();
    const store = makeStore(clock);
    await expect(stageAdmission(store, env, clock, { ...input, binding: "short" })).rejects.toThrow();
    await expect(stageAdmission(store, env, clock, { ...input, digest: "nope" })).rejects.toThrow();
    await expect(stageAdmission(store, env, clock, { ...input, tool: "Bad Tool" })).rejects.toThrow();
    await expect(stageAdmission(store, env, clock, { ...input, idempotencyKey: "x" })).rejects.toThrow();
    await expect(stageAdmission(store, env, clock, { ...input, ipBucket: "raw" })).rejects.toThrow();
    await expect(stageAdmission(store, env, clock, { ...input, sessionId: "short" })).rejects.toThrow();

    const noSession = makeStore(clock, false);
    await expect(stageAdmission(noSession, env, clock, input)).rejects.toBeInstanceOf(
      StagingUnavailableError,
    );
    expect(noSession.ttl(`admit:idx:${binding}`)).toBeNull();
  });

  it("invalidates all staged handles for a binding", async () => {
    const clock = new FakeClock();
    const store = makeStore(clock);
    const first = await stageAdmission(store, env, clock, input);
    const second = await stageAdmission(store, env, clock, {
      ...input,
      idempotencyKey: "synthetic_key_2",
    });
    expect(await invalidateStaging(store, binding)).toEqual({ deleted: 2, complete: true });
    expect(store.descriptorForTest(first.handle)).toBeNull();
    expect(store.descriptorForTest(second.handle)).toBeNull();
    expect(await invalidateStaging(store, binding)).toEqual({ deleted: 0, complete: true });
  });

  it("keeps a foreign binding's handle intact during purge", async () => {
    const clock = new FakeClock();
    const store = makeStore(clock);
    const staged = await stageAdmission(store, env, clock, input);
    const other = await stageAdmission(store, env, clock, {
      ...input,
      binding: "d".repeat(64),
    });
    await invalidateStaging(store, binding);
    expect(store.descriptorForTest(staged.handle)).toBeNull();
    expect(store.descriptorForTest(other.handle)).not.toBeNull();
  });

  it("reports bounded partial purge and completes on retry", async () => {
    const clock = new FakeClock();
    const store = makeStore(clock);
    const staged = [];
    for (let index = 0; index < 3; index += 1) {
      staged.push(
        await stageAdmission(store, env, clock, {
          ...input,
          idempotencyKey: `synthetic_key_${index + 1}`,
        }),
      );
    }
    const first = await invalidateStaging(store, binding, { maxKeys: 2 });
    expect(first).toEqual({ deleted: 2, complete: false });
    const remaining = store.descriptorForTest(staged[2]!.handle);
    expect(remaining).not.toBeNull();
    const second = await invalidateStaging(store, binding, { maxKeys: 2 });
    expect(second).toEqual({ deleted: 1, complete: true });
    expect(store.descriptorForTest(staged[2]!.handle)).toBeNull();
  });

  it("prevents a stale stage after session deletion or purge from resurrecting", async () => {
    const clock = new FakeClock();
    const store = makeStore(clock);
    const existing = await stageAdmission(store, env, clock, input);
    await invalidateStaging(store, binding);
    store.endSession(sessionId);
    await expect(
      stageAdmission(store, env, clock, { ...input, idempotencyKey: "synthetic_key_2" }),
    ).rejects.toBeInstanceOf(StagingUnavailableError);
    expect(store.descriptorForTest(existing.handle)).toBeNull();
    expect(await invalidateStaging(store, binding)).toEqual({ deleted: 0, complete: true });
  });
});
