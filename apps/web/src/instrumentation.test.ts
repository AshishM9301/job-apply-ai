import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { register } from "./instrumentation";
import { ConfigurationError, resetServerEnv } from "./server/config/env";

const SENTINEL = "CANARY_SECRET_VALUE_do_not_log";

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

beforeEach(() => {
  resetServerEnv();
  vi.spyOn(console, "info").mockImplementation(() => undefined);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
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

    expect(console.info).not.toHaveBeenCalled();
    expect(console.error).not.toHaveBeenCalled();
  });

  it("logs one summary at startup", async () => {
    setEnv({ NEXT_RUNTIME: "nodejs", NEXT_PHASE: undefined });

    await register();

    expect(console.info).toHaveBeenCalledTimes(1);
    const line = String(vi.mocked(console.info).mock.calls[0]?.[0]);
    expect(line).toContain("app_env");
  });

  it("is a no-op during next build", async () => {
    setEnv({
      ...productionEnv(),
      NEXT_PHASE: "phase-production-build",
      APPLYSMART_REDIS_URL: "",
    });

    await expect(register()).resolves.toBeUndefined();

    expect(console.error).not.toHaveBeenCalled();
  });

  it("rethrows invalid runtime configuration without echoing values", async () => {
    setEnv({ ...productionEnv(), APPLYSMART_REDIS_URL: SENTINEL });

    await expect(register()).rejects.toBeInstanceOf(ConfigurationError);

    expect(console.error).toHaveBeenCalledTimes(1);
    const logged = vi.mocked(console.error).mock.calls.flat().join(" ");
    expect(logged).toContain("APPLYSMART_REDIS_URL");
    expect(logged).not.toContain(SENTINEL);
  });
});
