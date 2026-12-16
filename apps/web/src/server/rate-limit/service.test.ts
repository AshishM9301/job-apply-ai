import { describe, expect, it } from "vitest";
import { parseServerEnv } from "@/server/config/env";
import type { Clock } from "@/server/session/types";
import { RateLimitRejectedError, RateLimitUnavailableError } from "./errors";
import { canonicalizeGroup, deriveIpBucket } from "./ip";
import {
  MemoryRateLimitStore,
  globalBucket,
  ruleKey,
  type RateLimitStore,
} from "./limiter";
import {
  buildJobQuotaRules,
  consumeJobQuota,
  enforceRateLimit,
  ipRequestRule,
  ipRequestRuleForGroup,
  utcDayStart,
} from "./service";

class FakeClock implements Clock {
  constructor(public seconds = 1_700_000_000) {}
  now(): number {
    return this.seconds;
  }
  advance(seconds: number): void {
    this.seconds += seconds;
  }
}

/** Synthetic test master only; production requires an operator-generated key. */
const TEST_KEY = "9".repeat(64);
const env = parseServerEnv({
  APPLYSMART_APP_ENV: "development",
  APPLYSMART_RATE_LIMIT_IP_REQUESTS: "2",
  APPLYSMART_RATE_LIMIT_IP_WINDOW: "60s",
  APPLYSMART_RATE_LIMIT_IP_DAILY: "3",
  APPLYSMART_RATE_LIMIT_SESSION_DAILY: "2",
  APPLYSMART_RATE_LIMIT_SESSION_ACTIVE: "2",
  APPLYSMART_RATE_LIMIT_GLOBAL_DAILY: "10",
});

const ipGroup = canonicalizeGroup("192.168.0.1") ?? "unknown";
const bindingA = "a".repeat(64);
const bindingB = "b".repeat(64);

describe("61-second window crossing UTC midnight", () => {
  it("keeps one allowance across midnight and resets only at the next window", async () => {
    const midnight = Math.floor(Date.UTC(2026, 0, 2, 0, 0, 0) / 1000);
    const width = 61;
    const start = Math.floor((midnight - 1) / width) * width;
    expect(start).toBeLessThan(midnight);
    expect(start + width).toBeGreaterThan(midnight);
    expect(midnight % width).not.toBe(0);

    const clock = new FakeClock(midnight - 1);
    const store = new MemoryRateLimitStore(clock);
    const runtime = { env: { ...env, rateLimitIpWindow: width }, clock, store };
    const first = ipRequestRuleForGroup(ipGroup, TEST_KEY, runtime.env, clock.now());
    expect(first.windowStart).toBe(start);
    await expect(enforceRateLimit(runtime, [first])).resolves.toBeUndefined();
    await expect(enforceRateLimit(runtime, [first])).resolves.toBeUndefined();

    clock.seconds = midnight + 5;
    const across = ipRequestRuleForGroup(ipGroup, TEST_KEY, runtime.env, clock.now());
    expect(across.windowStart).toBe(first.windowStart);
    expect(across.bucket).toBe(first.bucket);
    await expect(enforceRateLimit(runtime, [across])).rejects.toBeInstanceOf(
      RateLimitRejectedError,
    );

    clock.seconds = start + width + 1;
    const next = ipRequestRuleForGroup(ipGroup, TEST_KEY, runtime.env, clock.now());
    expect(next.windowStart).toBe(start + width);
    expect(next.bucket).not.toBe(first.bucket);
    await expect(enforceRateLimit(runtime, [next])).resolves.toBeUndefined();
  });

  it("derives the bucket from the window start, not the request time", () => {
    const now = Math.floor(Date.UTC(2026, 0, 2, 0, 0, 30) / 1000);
    const rule = ipRequestRuleForGroup(ipGroup, TEST_KEY, env, now);
    expect(rule.bucket).toBe(deriveIpBucket(TEST_KEY, ipGroup, rule.windowStart));
  });
});

describe("job quota API (for T-024/T-025)", () => {
  it("shares IP/global counters while keeping per-session quotas separate", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    const runtime = { env, clock, store };
    const input = (binding: string) => ({
      sessionBinding: binding,
      ipBucket: globalBucket(),
      activeJobs: 0,
    });
    await consumeJobQuota(runtime, input(bindingA));
    await consumeJobQuota(runtime, input(bindingA));
    await consumeJobQuota(runtime, input(bindingB));
    const writesBefore = store.writes.length;
    await expect(consumeJobQuota(runtime, input(bindingB))).rejects.toBeInstanceOf(
      RateLimitRejectedError,
    );
    expect(store.writes).toHaveLength(writesBefore);
    const globalRule = buildJobQuotaRules(input(bindingB), env, clock.now())[2]!;
    expect(store.peek(ruleKey(globalRule))?.count).toBe(3);
  });

  it("resets daily quotas at UTC midnight", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    const runtime = { env, clock, store };
    const input = { sessionBinding: bindingA, ipBucket: globalBucket(), activeJobs: 0 };
    await consumeJobQuota(runtime, input);
    await expect(consumeJobQuota(runtime, input)).resolves.toBeUndefined();
    await expect(consumeJobQuota(runtime, input)).rejects.toBeInstanceOf(RateLimitRejectedError);
    clock.seconds = utcDayStart(clock.now() + 86_400);
    await expect(consumeJobQuota(runtime, input)).resolves.toBeUndefined();
  });

  it("rejects at the active-jobs cap without consuming daily quotas", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    await expect(
      consumeJobQuota(
        { env, clock, store },
        { sessionBinding: bindingA, ipBucket: globalBucket(), activeJobs: 2 },
      ),
    ).rejects.toBeInstanceOf(RateLimitRejectedError);
    expect(store.writes).toEqual([]);
  });

  it("fails closed when the store is unavailable", async () => {
    const clock = new FakeClock();
    const broken: RateLimitStore = {
      async consume() {
        throw new Error("raw driver text with redis:// url");
      },
    };
    try {
      await enforceRateLimit({ env, clock, store: broken }, [
        ipRequestRule(globalBucket(), env, clock.now()),
      ]);
      expect.fail("expected failure");
    } catch (error) {
      expect(error).toBeInstanceOf(RateLimitUnavailableError);
      expect((error as Error).message).not.toContain("redis://");
      expect((error as Error).message).not.toContain(globalBucket());
    }
  });
});
