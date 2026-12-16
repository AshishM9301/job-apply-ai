import { afterEach, describe, expect, it } from "vitest";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import {
  ConfigurationError,
  REDACTED,
  Redacted,
  WEB_ENV_NAMES,
  getServerEnv,
  parseServerEnv,
  resetServerEnv,
  sanitizeUrl,
  toSafeSummary,
} from "./env";
import { MAX_DURATION_SECONDS, parseDuration, parsePositiveInt } from "./parsers";

const SENTINEL = "CANARY_SECRET_VALUE_do_not_log";

const originalEnv = new Map<string, string | undefined>();

function setEnv(vars: Record<string, string>): void {
  for (const [key, value] of Object.entries(vars)) {
    if (!originalEnv.has(key)) originalEnv.set(key, process.env[key]);
    process.env[key] = value;
  }
}

function clearEnv(...keys: string[]): void {
  for (const key of keys) {
    if (!originalEnv.has(key)) originalEnv.set(key, process.env[key]);
    delete process.env[key];
  }
}

afterEach(() => {
  for (const [key, value] of originalEnv) {
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
  originalEnv.clear();
  resetServerEnv();
});

describe("duration vectors (shared with the AI service)", () => {
  it("accepts the canonical vectors", () => {
    const vectors: Array<[string | number, number]> = [
      ["90s", 90],
      ["30m", 1800],
      ["12h", 43200],
      ["1d", 86400],
      ["45", 45],
      [" 90s ", 90],
      [45, 45],
    ];
    for (const [value, expected] of vectors) {
      expect(parseDuration(value), String(value)).toBe(expected);
    }
  });

  it("rejects the canonical vectors", () => {
    const vectors: Array<string | number> = [
      "0",
      "0s",
      "-5",
      "abc",
      "10w",
      "1.5h",
      "",
      0,
      -1,
      MAX_DURATION_SECONDS + 1,
    ];
    for (const value of vectors) {
      expect(() => parseDuration(value), String(value)).toThrow();
    }
  });
});

describe("positive integer vectors", () => {
  it("accepts positive integers within the bound", () => {
    expect(parsePositiveInt("20", 10_000)).toBe(20);
    expect(parsePositiveInt(1, 10_000)).toBe(1);
    expect(parsePositiveInt("10000", 10_000)).toBe(10_000);
  });

  it("rejects zero, negatives, non-numeric, and overflow", () => {
    for (const value of ["0", "-1", "abc", "1.5", 0, -1]) {
      expect(() => parsePositiveInt(value, 10_000), String(value)).toThrow();
    }
    expect(() => parsePositiveInt("10001", 10_000)).toThrow();
  });
});

describe("web environment schema", () => {
  it("applies defaults to a minimal environment", () => {
    const env = parseServerEnv({});
    expect(env.appEnv).toBe("development");
    expect(env.logLevel).toBe("INFO");
    expect(env.publicOrigin).toBeNull();
    expect(env.redisUrl).toBeNull();
    expect(env.sessionCookieSecret).toBeNull();
    expect(env.internalHmacSecret).toBeNull();
    expect(env.sessionIdleTtl).toBe(12 * 3600);
    expect(env.sessionAbsoluteTtl).toBe(24 * 3600);
    expect(env.resultRetention).toBe(30 * 60);
    expect(env.rateLimitSessionDaily).toBe(20);
  });

  it("requires each production variable and names it", () => {
    const production: Record<string, string> = {
      APPLYSMART_APP_ENV: "production",
      APPLYSMART_PUBLIC_ORIGIN: "http://127.0.0.1:3000",
      APPLYSMART_REDIS_URL: "redis://127.0.0.1:6379/0",
      APPLYSMART_SESSION_COOKIE_SECRET: "a".repeat(32),
      APPLYSMART_INTERNAL_HMAC_SECRET: "b".repeat(32),
      APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET: "5".repeat(64),
    };
    expect(() => parseServerEnv(production)).not.toThrow();

    for (const name of [
      "APPLYSMART_PUBLIC_ORIGIN",
      "APPLYSMART_REDIS_URL",
      "APPLYSMART_SESSION_COOKIE_SECRET",
      "APPLYSMART_INTERNAL_HMAC_SECRET",
      "APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET",
    ]) {
      const env: Record<string, string> = { ...production };
      delete env[name];
      expect(() => parseServerEnv(env), name).toThrow(ConfigurationError);
      expect(() => parseServerEnv(env), name).toThrow(name);
    }
  });

  it("rejects invalid URL, duration, and integer values by name only", () => {
    const cases: Array<[string, string]> = [
      ["APPLYSMART_PUBLIC_ORIGIN", SENTINEL],
      ["APPLYSMART_SESSION_IDLE_TTL", "0"],
      ["APPLYSMART_RATE_LIMIT_SESSION_DAILY", "abc"],
    ];
    for (const [name, value] of cases) {
      try {
        parseServerEnv({ [name]: value });
        expect.fail(`expected ${name} to be rejected`);
      } catch (error) {
        expect(error).toBeInstanceOf(ConfigurationError);
        const message = (error as ConfigurationError).message;
        expect(message).toContain(name);
        expect(message).not.toContain(value);
      }
    }
  });

  it("ignores unknown non-AI variables", () => {
    const env = parseServerEnv({
      APPLYSMART_WEB_UNKNOWN: "x",
      APPLYSMART_AI_INFERENCE_PROVIDER: "mock",
      UNRELATED: "y",
    });
    expect(env.appEnv).toBe("development");
  });
});

describe("secret handling", () => {
  it("redacts secrets in the safe summary and never echoes them", () => {
    const secretSentinel = SENTINEL + "_".repeat(8);
    const env = parseServerEnv({
      APPLYSMART_REDIS_URL: `redis://:${SENTINEL}@127.0.0.1:6379/0`,
      APPLYSMART_SESSION_COOKIE_SECRET: secretSentinel,
      APPLYSMART_INTERNAL_HMAC_SECRET: secretSentinel,
    });
    const summary = toSafeSummary(env);
    expect(summary.redis_url).toBe(REDACTED);
    expect(summary.session_cookie_secret).toBe(REDACTED);
    expect(summary.internal_hmac_secret).toBe(REDACTED);
    expect(JSON.stringify(summary)).not.toContain(SENTINEL);
    expect(String(env.redisUrl)).toBe(REDACTED);
    expect(JSON.stringify(env.redisUrl)).toBe(`"${REDACTED}"`);
    expect(env.redisUrl?.reveal()).toContain(SENTINEL);
  });

  it("strips URL userinfo from the summary", () => {
    const env = parseServerEnv({
      APPLYSMART_PUBLIC_ORIGIN: "http://user:SUPERSECRET@example.com/path",
    });
    expect(sanitizeUrl("http://user:SUPERSECRET@example.com/path")).toBe(
      "http://example.com/path",
    );
    expect(JSON.stringify(toSafeSummary(env))).not.toContain("SUPERSECRET");
    expect(toSafeSummary(env).public_origin).toBe("http://example.com/path");
  });

  it("keeps the Redacted wrapper opaque in string contexts", () => {
    const secret = new Redacted(SENTINEL);
    expect(`${secret}`).toBe(REDACTED);
    expect(secret.reveal()).toBe(SENTINEL);
  });
});

describe("getServerEnv", () => {
  it("caches until reset", () => {
    setEnv({ APPLYSMART_LOG_LEVEL: "DEBUG" });
    expect(getServerEnv().logLevel).toBe("DEBUG");
    setEnv({ APPLYSMART_LOG_LEVEL: "ERROR" });
    expect(getServerEnv().logLevel).toBe("DEBUG");
    resetServerEnv();
    expect(getServerEnv().logLevel).toBe("ERROR");
    clearEnv("APPLYSMART_LOG_LEVEL");
  });
});

describe("secret and Redis URL enforcement", () => {
  const SHORT_SENTINEL = "CANARY_SHORT";

  it("rejects short secrets by variable name only", () => {
    for (const name of [
      "APPLYSMART_SESSION_COOKIE_SECRET",
      "APPLYSMART_INTERNAL_HMAC_SECRET",
    ]) {
      try {
        parseServerEnv({ [name]: SHORT_SENTINEL });
        expect.fail(`expected ${name} to be rejected`);
      } catch (error) {
        expect(error).toBeInstanceOf(ConfigurationError);
        const message = (error as ConfigurationError).message;
        expect(message).toContain(name);
        expect(message).not.toContain(SHORT_SENTINEL);
      }
    }
  });

  it("accepts secrets of exactly 32 characters", () => {
    const env = parseServerEnv({
      APPLYSMART_SESSION_COOKIE_SECRET: "a".repeat(32),
      APPLYSMART_INTERNAL_HMAC_SECRET: "b".repeat(32),
    });
    expect(env.sessionCookieSecret?.reveal()).toHaveLength(32);
    expect(env.internalHmacSecret?.reveal()).toHaveLength(32);
  });

  it("rejects malformed and non-Redis URLs by variable name only", () => {
    for (const value of ["not-a-redis-url", "http://localhost:6379/0", SENTINEL]) {
      try {
        parseServerEnv({ APPLYSMART_REDIS_URL: value });
        expect.fail("expected APPLYSMART_REDIS_URL to be rejected");
      } catch (error) {
        expect(error).toBeInstanceOf(ConfigurationError);
        const message = (error as ConfigurationError).message;
        expect(message).toContain("APPLYSMART_REDIS_URL");
        expect(message).not.toContain(value);
      }
    }
  });

  it("accepts redis:// and rediss:// URLs and redacts them", () => {
    for (const value of ["redis://localhost:6379/0", "rediss://:synthetic@cache:6380/0"]) {
      const env = parseServerEnv({ APPLYSMART_REDIS_URL: value });
      expect(env.redisUrl?.reveal()).toBe(value);
      expect(toSafeSummary(env).redis_url).toBe(REDACTED);
    }
  });

  it("treats empty values as absent in development", () => {
    const env = parseServerEnv({
      APPLYSMART_REDIS_URL: "",
      APPLYSMART_SESSION_COOKIE_SECRET: "",
      APPLYSMART_INTERNAL_HMAC_SECRET: "",
    });
    expect(env.redisUrl).toBeNull();
    expect(env.sessionCookieSecret).toBeNull();
    expect(env.internalHmacSecret).toBeNull();
  });

  it("fails empty values in production", () => {
    const production: Record<string, string> = {
      APPLYSMART_APP_ENV: "production",
      APPLYSMART_PUBLIC_ORIGIN: "http://127.0.0.1:3000",
      APPLYSMART_REDIS_URL: "redis://127.0.0.1:6379/0",
      APPLYSMART_SESSION_COOKIE_SECRET: "a".repeat(32),
      APPLYSMART_INTERNAL_HMAC_SECRET: "b".repeat(32),
    };
    for (const name of [
      "APPLYSMART_REDIS_URL",
      "APPLYSMART_SESSION_COOKIE_SECRET",
      "APPLYSMART_INTERNAL_HMAC_SECRET",
    ]) {
      const env = { ...production, [name]: "" };
      expect(() => parseServerEnv(env), name).toThrow(name);
    }
  });
});

describe("contract coverage and server boundary", () => {
  it("documents every web variable in .env.example", () => {
    const envExamplePath = join(process.cwd(), "..", "..", ".env.example");
    const content = readFileSync(envExamplePath, "utf8");
    for (const name of WEB_ENV_NAMES) {
      expect(content, name).toContain(name);
    }
  });

  it("is never imported from a client module", () => {
    const srcRoot = join(process.cwd(), "src");
    const offenders: string[] = [];
    const walk = (dir: string): void => {
      for (const entry of readdirSync(dir)) {
        const full = join(dir, entry);
        if (statSync(full).isDirectory()) {
          walk(full);
        } else if (/\.(ts|tsx)$/.test(entry)) {
          const content = readFileSync(full, "utf8");
          const isClient = /^\s*["']use client["']/.test(content);
          if (isClient && /server\/config/.test(content)) {
            offenders.push(full);
          }
        }
      }
    };
    walk(srcRoot);
    expect(offenders).toEqual([]);
  });
});
