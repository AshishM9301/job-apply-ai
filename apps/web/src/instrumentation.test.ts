import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { register } from "./instrumentation";
import { ConfigurationError, resetServerEnv } from "./server/config/env";

const SENTINEL = "CANARY_SECRET_VALUE_do_not_log!";

const managedEnv = new Map<string, string | undefined>();

function setEnv(vars: Record<string, string | undefined>): void {
  for (const [key, value] of Object.entries(vars)) {
    if (!managedEnv.has(key)) managedEnv.set(key, process.env[key]);
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
}

function productionEnv(): Record<string, string> {
  return {
    NEXT_RUNTIME: "nodejs",
    APPLYSMART_APP_ENV: "production",
    APPLYSMART_PUBLIC_ORIGIN: "http://127.0.0.1:3000",
    APPLYSMART_REDIS_URL: "redis://127.0.0.1:6379/0",
    APPLYSMART_SESSION_COOKIE_SECRET: "a".repeat(32),
    APPLYSMART_INTERNAL_HMAC_SECRET: "b".repeat(32),
  };
}

function loggedLines(): string[] {
  return vi.mocked(console.log).mock.calls.map((call) => String(call[0]));
}

beforeEach(() => {
  resetServerEnv();
  vi.spyOn(console, "log").mockImplementation(() => undefined);
});

afterEach(() => {
  for (const [key, value] of managedEnv) {
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
  managedEnv.clear();
  resetServerEnv();
  vi.restoreAllMocks();
});

describe("instrumentation register", () => {
  it("does nothing outside the nodejs runtime", async () => {
    setEnv({ NEXT_RUNTIME: undefined, NEXT_PHASE: undefined });

    await expect(register()).resolves.toBeUndefined();

    expect(console.log).not.toHaveBeenCalled();
  });

  it("logs one structured summary at startup", async () => {
    setEnv({ NEXT_RUNTIME: "nodejs", NEXT_PHASE: undefined });

    await register();

    expect(console.log).toHaveBeenCalledTimes(1);
    const line = loggedLines()[0] ?? "";
    const event = JSON.parse(line) as Record<string, unknown>;
    expect(event.event).toBe("config.loaded");
    expect(event.service).toBe("web");
    expect(event.counts).toMatchObject({
      missingProductionRequired: expect.any(Number),
    });
    expect(line).not.toContain("redis://");
  });

  it("is a no-op during next build", async () => {
    setEnv({
      ...productionEnv(),
      NEXT_PHASE: "phase-production-build",
      APPLYSMART_REDIS_URL: "",
    });

    await expect(register()).resolves.toBeUndefined();

    expect(console.log).not.toHaveBeenCalled();
  });

  it("rethrows invalid configuration and emits a value-free error event", async () => {
    setEnv({ ...productionEnv(), APPLYSMART_REDIS_URL: SENTINEL });

    await expect(register()).rejects.toBeInstanceOf(ConfigurationError);

    expect(console.log).toHaveBeenCalledTimes(1);
    const line = loggedLines()[0] ?? "";
    const event = JSON.parse(line) as Record<string, unknown>;
    expect(event.event).toBe("config.invalid");
    expect(event.errorCode).toBe("E_CONFIGURATION");
    expect(line).not.toContain(SENTINEL);
    expect(line).not.toContain("APPLYSMART_REDIS_URL");
  });
});
