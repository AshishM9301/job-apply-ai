import { describe, expect, it } from "vitest";
import { parseServerEnv } from "@/server/config/env";
import type { Clock } from "@/server/session/types";
import { RateLimitRejectedError, RateLimitUnavailableError } from "./errors";
import {
  DEV_RATE_LIMIT_HMAC_KEY,
  canonicalizeGroup,
  deriveIpBucket,
} from "./ip";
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

const env = parseServerEnv({
  APPLYSMART_APP_ENV: "development",
  APPLYSMART_RATE_LIMIT_IP_REQUESTS: "2",
  APPLYSMART_RATE_LIMIT_IP_WINDOW: "60s",
  APPLYSMART_RATE_LIMIT_IP_DAILY: "3",
  APPLYSMART_RATE_LIMIT_SESSION_DAILY: "2",
  APPLYSMART_RATE_LIMIT_SESSION_ACTIVE: "2",
  APPLYSMART_RATE_LIMIT_GLOBAL_DAILY: "10",
});

// Injected only for the rotation vector: production config caps windows at 1h.
const longWindowEnv = { ...env, rateLimitIpWindow: 7 * 3600 };
const ipGroup = canonicalizeGroup("192.168.0.1") ?? "unknown";
const bindingA = "a".repeat(64);
const bindingB = "b".repeat(64);

describe("short-window rule and UTC rotation boundary", () => {
  it("keeps one bucket across a UTC-midnight-spanning window", async () => {
    const now = Math.floor(Date.UTC(2026, 0, 1, 21, 0, 0) / 1000);
    const clock = new FakeClock(now);
    const store = new MemoryRateLimitStore(clock);
    const first = ipRequestRuleForGroup(ipGroup, DEV_RATE_LIMIT_HMAC_KEY, longWindowEnv, now);
    expect(first.windowEnd - first.windowStart).toBe(7 * 3600);
    await expect(enforceRateLimit({ env, clock, store }, [first])).resolves.toBeUndefined();
    await expect(enforceRateLimit({ env, clock, store }, [first])).resolves.toBeUndefined();

    const afterMidnight = ipRequestRuleForGroup(
      ipGroup,
      DEV_RATE_LIMIT_HMAC_KEY,
      longWindowEnv,
      now + 4 * 3600,
    );
    expect(afterMidnight.windowStart).toBe(first.windowStart);
    expect(afterMidnight.bucket).toBe(first.bucket);
    await expect(
      enforceRateLimit({ env, clock, store }, [afterMidnight]),
    ).rejects.toBeInstanceOf(RateLimitRejectedError);

    const later = ipRequestRuleForGroup(
      ipGroup,
      DEV_RATE_LIMIT_HMAC_KEY,
      longWindowEnv,
      now + 8 * 3600,
    );
    clock.advance(8 * 3600);
    await expect(enforceRateLimit({ env, clock, store }, [later])).resolves.toBeUndefined();
  });

  it("uses the bucket derived from the window start, not the request time", () => {
    const now = Math.floor(Date.UTC(2026, 0, 1, 21, 0, 0) / 1000);
    const rule = ipRequestRuleForGroup(
      ipGroup,
      DEV_RATE_LIMIT_HMAC_KEY,
      longWindowEnv,
      now + 3600,
    );
    expect(rule.bucket).toBe(
      deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, ipGroup, rule.windowStart),
    );
  });
});

describe("job quota API (for T-024/T-025)", () => {
  it("shares IP/global counters while keeping per-session quotas separate", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    const runtime = { env, clock, store };
    await consumeJobQuota(runtime, {
      sessionBinding: bindingA,
      ipBucket: globalBucket(),
      activeJobs: 0,
    });
    await consumeJobQuota(runtime, {
      sessionBinding: bindingA,
      ipBucket: globalBucket(),
      activeJobs: 0,
    });
    await consumeJobQuota(runtime, {
      sessionBinding: bindingB,
      ipBucket: globalBucket(),
      activeJobs: 0,
    });
    // IP daily limit is 3, so the next submission is rejected with no extra writes.
    const writesBefore = store.writes.length;
    await expect(
      consumeJobQuota(runtime, {
        sessionBinding: bindingB,
        ipBucket: globalBucket(),
        activeJobs: 0,
      }),
    ).rejects.toBeInstanceOf(RateLimitRejectedError);
    expect(store.writes).toHaveLength(writesBefore);
    expect(store.peek(ruleKey(buildJobQuotaRules({
      sessionBinding: bindingB,
      ipBucket: globalBucket(),
      activeJobs: 0,
    }, env, clock.now())[2]!))?.count).toBe(3);
  });

  it("resets daily quotas at UTC midnight", async () => {
    const clock = new FakeClock();
    const store = new MemoryRateLimitStore(clock);
    const runtime = { env, clock, store };
    const input = { sessionBinding: bindingA, ipBucket: globalBucket(), activeJobs: 0 };
    await consumeJobQuota(runtime, input);
    await expect(consumeJobQuota(runtime, input)).resolves.toBeUndefined();
    await expect(consumeJobQuota(runtime, input)).rejects.toBeInstanceOf(RateLimitRejectedError);

    clock.advance(utcDayStart(clock.now() + 86_400) - clock.now());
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
