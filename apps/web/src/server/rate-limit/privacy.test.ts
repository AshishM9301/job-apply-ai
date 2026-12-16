import { afterEach, describe, expect, it, vi } from "vitest";
import { parseServerEnv } from "@/server/config/env";
import { resetMetrics, snapshot } from "@/server/observability/metrics";
import { MemorySessionStore } from "@/server/session/store";
import type { Clock } from "@/server/session/types";
import { createServerCaller } from "@/server/trpc/caller";
import {
  DEV_RATE_LIMIT_HMAC_KEY,
  deriveIpBucket,
  resolveGroup,
} from "./ip";
import { MemoryRateLimitStore, ruleKey } from "./limiter";
import { ipRequestRuleForGroup } from "./service";

class FakeClock implements Clock {
  constructor(public seconds = 1_700_000_000) {}
  now(): number {
    return this.seconds;
  }
}

const RAW_IP = "198.51.100.77";
const HEADER_SENTINEL = "203.0.113.99";

const env = parseServerEnv({
  APPLYSMART_APP_ENV: "development",
  APPLYSMART_PUBLIC_ORIGIN: "http://127.0.0.1:3000",
  APPLYSMART_REDIS_URL: "redis://127.0.0.1:6379/0",
  APPLYSMART_SESSION_COOKIE_SECRET: "synthetic-cookie-secret-0123456789abcdef",
  APPLYSMART_INTERNAL_HMAC_SECRET: "synthetic-internal-hmac-secret-0123456789",
  APPLYSMART_RATE_LIMIT_TRUST_PROXY: "true",
  APPLYSMART_RATE_LIMIT_IP_REQUESTS: "1",
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  resetMetrics();
});

describe("privacy regression: no raw IP, header, or bucket in outputs", () => {
  it("keeps raw addresses out of keys and memory state", () => {
    const clock = new FakeClock();
    const headers = new Headers({
      "sec-fetch-site": "same-origin",
      "x-forwarded-for": `${HEADER_SENTINEL}, ${RAW_IP}`,
    });
    const group = resolveGroup(headers, { trustProxy: true, trustedHops: 1 });
    const rule = ipRequestRuleForGroup(group, DEV_RATE_LIMIT_HMAC_KEY, env, clock.now());
    expect(group).toBe(RAW_IP);
    expect(rule.bucket).toMatch(/^[0-9a-f]{64}$/);
    expect(ruleKey(rule)).not.toContain(RAW_IP);
    expect(ruleKey(rule)).not.toContain(HEADER_SENTINEL);
    expect(ruleKey(rule)).not.toContain(group);
    expect(deriveIpBucket(DEV_RATE_LIMIT_HMAC_KEY, group, clock.now())).not.toContain(RAW_IP);
  });

  it("does not leak sentinels into logs, metrics, errors, or responses", async () => {
    const logs: string[] = [];
    vi.spyOn(console, "log").mockImplementation((line?: unknown) => {
      logs.push(String(line));
    });
    const fetchSpy = vi.fn(() => Promise.reject(new Error("network forbidden")));
    vi.stubGlobal("fetch", fetchSpy);

    const clock = new FakeClock();
    const caller = await createServerCaller({
      headers: new Headers({
        "sec-fetch-site": "same-origin",
        "x-forwarded-for": `${HEADER_SENTINEL}, ${RAW_IP}`,
      }),
      responseHeaders: new Headers(),
      env,
      clock,
      store: new MemorySessionStore(clock),
      rateLimitStore: new MemoryRateLimitStore(clock),
    });
    await caller.session.ensure();
    let serialized = "";
    try {
      await caller.session.ensure();
    } catch (error) {
      serialized = JSON.stringify(error);
    }
    expect(serialized).toContain("TOO_MANY_REQUESTS");
    expect(JSON.stringify(logs)).not.toContain(RAW_IP);
    expect(JSON.stringify(logs)).not.toContain(HEADER_SENTINEL);
    expect(JSON.stringify(snapshot())).not.toContain(RAW_IP);
    expect(JSON.stringify(snapshot())).not.toContain(HEADER_SENTINEL);
    expect(serialized).not.toContain(RAW_IP);
    expect(serialized).not.toContain(HEADER_SENTINEL);
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
