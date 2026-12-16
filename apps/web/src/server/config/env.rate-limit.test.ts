import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { ConfigurationError, REDACTED, WEB_ENV_NAMES, parseServerEnv, toSafeSummary } from "./env";

const BASE = {
  APPLYSMART_APP_ENV: "development",
  APPLYSMART_PUBLIC_ORIGIN: "http://127.0.0.1:3000",
  APPLYSMART_REDIS_URL: "redis://127.0.0.1:6379/0",
  APPLYSMART_SESSION_COOKIE_SECRET: "a".repeat(32),
  APPLYSMART_INTERNAL_HMAC_SECRET: "b".repeat(32),
};

describe("rate-limit configuration", () => {
  it("exposes documented defaults", () => {
    const env = parseServerEnv(BASE);
    expect(env.rateLimitIpHmacSecret).toBeNull();
    expect(env.rateLimitTrustProxy).toBe(false);
    expect(env.rateLimitTrustedHops).toBe(1);
    expect(env.rateLimitIpRequests).toBe(120);
    expect(env.rateLimitIpWindow).toBe(60);
    expect(env.rateLimitIpDaily).toBe(100);
    expect(env.rateLimitSessionActive).toBe(2);
    expect(env.rateLimitSessionDaily).toBe(20);
    expect(env.rateLimitGlobalDaily).toBe(1000);
  });

  it("parses explicit values and requires the HMAC secret in production", () => {
    const env = parseServerEnv({
      ...BASE,
      APPLYSMART_APP_ENV: "production",
      APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET: "5".repeat(64),
      APPLYSMART_RATE_LIMIT_TRUST_PROXY: "true",
      APPLYSMART_RATE_LIMIT_TRUSTED_PROXY_HOPS: "3",
      APPLYSMART_RATE_LIMIT_IP_REQUESTS: "7",
      APPLYSMART_RATE_LIMIT_IP_WINDOW: "30s",
      APPLYSMART_RATE_LIMIT_IP_DAILY: "50",
      APPLYSMART_RATE_LIMIT_SESSION_ACTIVE: "4",
      APPLYSMART_RATE_LIMIT_GLOBAL_DAILY: "500",
    });
    expect(env.rateLimitTrustProxy).toBe(true);
    expect(env.rateLimitTrustedHops).toBe(3);
    expect(env.rateLimitIpRequests).toBe(7);
    expect(env.rateLimitIpWindow).toBe(30);
    expect(env.rateLimitGlobalDaily).toBe(500);
    expect(() => parseServerEnv({ ...BASE, APPLYSMART_APP_ENV: "production" })).toThrow(
      ConfigurationError,
    );
  });

  it("rejects invalid values by variable name only", () => {
    const cases: Array<[string, string]> = [
      ["APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET", "short"],
      ["APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET", "c".repeat(32)],
      ["APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET", "0".repeat(64)],
      ["APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET", "a".repeat(64)],
      ["APPLYSMART_RATE_LIMIT_TRUST_PROXY", "yes"],
      ["APPLYSMART_RATE_LIMIT_TRUSTED_PROXY_HOPS", "0"],
      ["APPLYSMART_RATE_LIMIT_TRUSTED_PROXY_HOPS", "9"],
      ["APPLYSMART_RATE_LIMIT_IP_REQUESTS", "0"],
      ["APPLYSMART_RATE_LIMIT_IP_DAILY", "100001"],
      ["APPLYSMART_RATE_LIMIT_SESSION_ACTIVE", "101"],
      ["APPLYSMART_RATE_LIMIT_GLOBAL_DAILY", "1000001"],
      ["APPLYSMART_RATE_LIMIT_IP_WINDOW", "2h"],
      ["APPLYSMART_RATE_LIMIT_IP_WINDOW", "abc"],
    ];
    for (const [name, value] of cases) {
      try {
        parseServerEnv({ ...BASE, [name]: value });
        expect.fail(`expected ${name} to be rejected`);
      } catch (error) {
        expect(error).toBeInstanceOf(ConfigurationError);
        expect((error as ConfigurationError).variables).toContain(name);
        expect((error as Error).message).not.toContain(value);
      }
    }
  });

  it("redacts the secret and documents every web variable", () => {
    const secret = "d7".repeat(32);
    const env = parseServerEnv({
      ...BASE,
      APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET: secret,
    });
    const summary = toSafeSummary(env);
    expect(summary.rate_limit_ip_hmac_secret).toBe(REDACTED);
    expect(JSON.stringify(summary)).not.toContain(secret);
    expect(env.rateLimitIpHmacSecret?.reveal()).toBe(secret);

    const example = readFileSync(
      join(process.cwd(), "..", "..", ".env.example"),
      "utf8",
    );
    for (const name of WEB_ENV_NAMES) {
      expect(example, name).toContain(name);
    }
  });
});
