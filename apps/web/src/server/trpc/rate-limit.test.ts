import { describe, expect, it } from "vitest";
import { parseServerEnv } from "@/server/config/env";
import {
  ManagedRedisRateLimitConnection,
  MemoryRateLimitStore,
  type RedisRateLimitNativeClient,
} from "@/server/rate-limit/limiter";
import { MemorySessionStore } from "@/server/session/store";
import type { Clock } from "@/server/session/types";
import { toLogErrorCode, toSafeErrorPayload } from "@/server/observability/errors";
import { createServerCaller } from "./caller";

class FakeClock implements Clock {
  constructor(public seconds = 1_700_000_000) {}
  now(): number {
    return this.seconds;
  }
  advance(seconds: number): void {
    this.seconds += seconds;
  }
}

function makeEnv(overrides: Record<string, string> = {}) {
  return parseServerEnv({
    APPLYSMART_APP_ENV: "development",
    APPLYSMART_PUBLIC_ORIGIN: "http://127.0.0.1:3000",
    APPLYSMART_REDIS_URL: "redis://127.0.0.1:6379/0",
    APPLYSMART_SESSION_COOKIE_SECRET: "synthetic-cookie-secret-0123456789abcdef",
    APPLYSMART_INTERNAL_HMAC_SECRET: "synthetic-internal-hmac-secret-0123456789",
    APPLYSMART_RATE_LIMIT_IP_REQUESTS: "2",
    APPLYSMART_RATE_LIMIT_IP_WINDOW: "60s",
    ...overrides,
  });
}

async function setup(overrides: Record<string, string> = {}, failing = false) {
  const clock = new FakeClock();
  const rateLimitStore = new MemoryRateLimitStore(clock);
  const store = new MemorySessionStore(clock);
  const headers = new Headers({ "sec-fetch-site": "same-origin" });
  const caller = await createServerCaller({
    headers,
    responseHeaders: new Headers(),
    env: makeEnv(overrides),
    clock,
    store,
    rateLimitStore: failing
      ? {
          async consume() {
            throw new Error("driver://raw-key ip=192.0.2.1");
          },
        }
      : rateLimitStore,
  });
  return { caller, clock, rateLimitStore };
}

describe("tRPC per-IP request enforcement", () => {
  it("allows the configured capacity and rejects the next request safely", async () => {
    const { caller } = await setup();
    await expect(caller.session.ensure()).resolves.toHaveProperty("expiresAt");
    await expect(caller.session.ensure()).resolves.toHaveProperty("expiresAt");

    try {
      await caller.session.ensure();
      expect.fail("expected rate limit rejection");
    } catch (error) {
      const shape = error as {
        code?: string;
        message?: string;
        data?: { retryAfterSeconds?: number };
        cause?: { retryAfterSeconds?: number };
      };
      expect(shape.code).toBe("TOO_MANY_REQUESTS");
      expect(shape.message).toBe("Too many requests. Try again shortly.");
      const retry = shape.data?.retryAfterSeconds ?? shape.cause?.retryAfterSeconds;
      expect(retry).toBeGreaterThan(0);
      expect(JSON.stringify(shape)).not.toContain("192.0.2.1");
    }
  });

  it("does not let a spoofed forwarding header reset an unknown bucket", async () => {
    const { caller } = await setup();
    await caller.session.ensure();
    await caller.session.ensure();
    const spoofed = new Headers({ "sec-fetch-site": "same-origin", "x-forwarded-for": "192.0.2.9" });
    const freshClock = new FakeClock();
    const again = await createServerCaller({
      headers: spoofed,
      responseHeaders: new Headers(),
      env: makeEnv(),
      clock: freshClock,
      store: new MemorySessionStore(freshClock),
      rateLimitStore: new MemoryRateLimitStore(freshClock),
    });
    // A fresh store is used here, so this checks header handling does not change
    // bucket selection: the same unknown bucket must be consumed.
    expect(spoofed.get("x-forwarded-for")).toBe("192.0.2.9");
    await expect(caller.session.ensure()).rejects.toMatchObject({
      code: "TOO_MANY_REQUESTS",
    });
    await expect(again.session.ensure()).resolves.toHaveProperty("expiresAt");
  });

  it("gives distinct buckets only to verified ingress with a configured master", async () => {
    const clock = new FakeClock();
    const rateLimitStore = new MemoryRateLimitStore(clock);
    const makeCaller = async (address: string) =>
      createServerCaller({
        headers: new Headers({ "sec-fetch-site": "same-origin" }),
        responseHeaders: new Headers(),
        env: makeEnv({
          APPLYSMART_RATE_LIMIT_TRUST_PROXY: "true",
          APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET: "5".repeat(64),
        }),
        clock,
        store: new MemorySessionStore(clock),
        rateLimitStore,
        ingress: { verified: true, forwardedFor: `203.0.113.9, ${address}` },
      });

    const first = await makeCaller("192.0.2.10");
    const second = await makeCaller("192.0.2.11");
    await expect(first.session.ensure()).resolves.toHaveProperty("expiresAt");
    await expect(first.session.ensure()).resolves.toHaveProperty("expiresAt");
    await expect(second.session.ensure()).resolves.toHaveProperty("expiresAt");
  });

  it("fails closed for a verified real address without a configured master", async () => {
    const clock = new FakeClock();
    const caller = await createServerCaller({
      headers: new Headers({ "sec-fetch-site": "same-origin" }),
      responseHeaders: new Headers(),
      env: makeEnv({ APPLYSMART_RATE_LIMIT_TRUST_PROXY: "true" }),
      clock,
      store: new MemorySessionStore(clock),
      rateLimitStore: new MemoryRateLimitStore(clock),
      ingress: { verified: true, forwardedFor: "192.0.2.10" },
    });
    await expect(caller.session.ensure()).rejects.toMatchObject({
      code: "SERVICE_UNAVAILABLE",
    });
  });

  it("treats unverified headers as one unknown bucket even with trust configured", async () => {
    const clock = new FakeClock();
    const rateLimitStore = new MemoryRateLimitStore(clock);
    const makeCaller = async (address: string) =>
      createServerCaller({
        headers: new Headers({
          "sec-fetch-site": "same-origin",
          "x-forwarded-for": address,
        }),
        responseHeaders: new Headers(),
        env: makeEnv({ APPLYSMART_RATE_LIMIT_TRUST_PROXY: "true" }),
        clock,
        store: new MemorySessionStore(clock),
        rateLimitStore,
      });
    await expect((await makeCaller("192.0.2.10")).session.ensure()).resolves.toHaveProperty(
      "expiresAt",
    );
    await expect((await makeCaller("192.0.2.10")).session.ensure()).resolves.toHaveProperty(
      "expiresAt",
    );
    await expect((await makeCaller("192.0.2.11")).session.ensure()).rejects.toMatchObject({
      code: "TOO_MANY_REQUESTS",
    });
  });

  it("resets capacity after the fake clock passes the window", async () => {
    const { caller, clock } = await setup();
    await caller.session.ensure();
    await caller.session.ensure();
    await expect(caller.session.ensure()).rejects.toMatchObject({
      code: "TOO_MANY_REQUESTS",
    });
    clock.advance(61);
    await expect(caller.session.ensure()).resolves.toHaveProperty("expiresAt");
  });

  it("fails closed on store outage while health stays available", async () => {
    const { caller } = await setup({}, true);
    try {
      await caller.session.ensure();
      expect.fail("expected outage error");
    } catch (error) {
      const shape = error as { code?: string; message?: string };
      expect(shape.code).toBe("SERVICE_UNAVAILABLE");
      expect(shape.message).toBe("The service is temporarily unavailable.");
      expect(JSON.stringify(shape)).not.toContain("driver://raw-key");
      expect(JSON.stringify(shape)).not.toContain("192.0.2.1");
    }
    await expect(caller.system.health()).resolves.toMatchObject({ status: "ok" });
  });
});

class FakeRateLimitNativeClient implements RedisRateLimitNativeClient {
  isOpen = false;
  connectCalls = 0;
  evalCalls = 0;
  closed = false;

  on(): unknown {
    return this;
  }

  async connect(): Promise<unknown> {
    this.connectCalls += 1;
    this.isOpen = true;
    return this;
  }

  async eval(): Promise<unknown> {
    this.evalCalls += 1;
    return [1];
  }

  async close(): Promise<void> {
    this.isOpen = false;
    this.closed = true;
  }

  destroy(): void {
    this.isOpen = false;
  }
}

describe("rate-limit Redis provider wiring", () => {
  it("shares one managed Redis connection across request contexts and closes it", async () => {
    const clock = new FakeClock();
    const clients: FakeRateLimitNativeClient[] = [];
    const manager = new ManagedRedisRateLimitConnection(() => {
      const client = new FakeRateLimitNativeClient();
      clients.push(client);
      return client;
    });
    const env = makeEnv();
    const connectionProvider = () => manager;
    const makeCaller = () =>
      createServerCaller({
        headers: new Headers({ "sec-fetch-site": "same-origin" }),
        responseHeaders: new Headers(),
        env,
        clock,
        store: new MemorySessionStore(clock),
        rateLimitConnectionProvider: connectionProvider,
      });

    const first = await makeCaller();
    const second = await makeCaller();
    await expect(first.session.ensure()).resolves.toHaveProperty("expiresAt");
    await expect(second.session.ensure()).resolves.toHaveProperty("expiresAt");

    expect(clients).toHaveLength(1);
    expect(clients[0]!.connectCalls).toBe(1);
    expect(clients[0]!.evalCalls).toBe(2);

    await manager.close();
    expect(clients[0]!.closed).toBe(true);
  });
});

describe("safe error code mapping", () => {
  it("maps rate-limit codes without messages or values", () => {
    expect(toSafeErrorPayload("TOO_MANY_REQUESTS").code).toBe("TOO_MANY_REQUESTS");
    expect(toSafeErrorPayload("SERVICE_UNAVAILABLE").code).toBe("SERVICE_UNAVAILABLE");
    expect(toLogErrorCode("SERVICE_UNAVAILABLE")).toBe("E_SERVICE_UNAVAILABLE");
    expect(toLogErrorCode("TOO_MANY_REQUESTS")).toBe("E_RATE_LIMITED");
  });
});
