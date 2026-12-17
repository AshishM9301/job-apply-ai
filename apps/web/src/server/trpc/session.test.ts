import { describe, expect, it } from "vitest";
import { parseServerEnv } from "@/server/config/env";
import { signSessionId, verifySignedCookie } from "@/server/session/crypto";
import { ORIGIN_REJECTION_MESSAGE } from "@/server/session/origin";
import { MemoryRateLimitStore } from "@/server/rate-limit/limiter";
import { MemorySessionStore } from "@/server/session/store";
import {
  SessionStoreUnavailableError,
  type SessionPurgeClient,
  type SessionStore,
} from "@/server/session/types";
import { createServerCaller } from "./caller";
import type { ContextInput } from "./init";

const COOKIE_SECRET = "synthetic-cookie-secret-0123456789abcdef";
const HMAC_SECRET = "synthetic-internal-hmac-secret-0123456789";
const ORIGIN = "http://127.0.0.1:3000";

const env = parseServerEnv({
  APPLYSMART_APP_ENV: "development",
  APPLYSMART_PUBLIC_ORIGIN: ORIGIN,
  APPLYSMART_REDIS_URL: "redis://127.0.0.1:6379/0",
  APPLYSMART_SESSION_COOKIE_SECRET: COOKIE_SECRET,
  APPLYSMART_INTERNAL_HMAC_SECRET: HMAC_SECRET,
  APPLYSMART_SESSION_IDLE_TTL: "12h",
  APPLYSMART_SESSION_ABSOLUTE_TTL: "24h",
});

class FakeClock {
  constructor(public seconds = 1_700_000_000) {}
  now(): number {
    return this.seconds;
  }
  advance(seconds: number): void {
    this.seconds += seconds;
  }
}

async function setup(options: Partial<ContextInput> = {}) {
  const clock = new FakeClock();
  const store = new MemorySessionStore(clock);
  const headers = new Headers({ "sec-fetch-site": "same-origin" });
  const responseHeaders = new Headers();
  const caller = await createServerCaller({
    headers,
    responseHeaders,
    env,
    store,
    clock,
    rateLimitStore: new MemoryRateLimitStore(clock),
    purge: { async purgeSessionBinding() {} } satisfies SessionPurgeClient,
    ...options,
  });
  return { caller, store, headers, responseHeaders };
}

function cookieValue(responseHeaders: Headers): string {
  const setCookie = responseHeaders.get("set-cookie");
  if (setCookie === null) throw new Error("missing set-cookie");
  const match = /applysmart_session=([^;]*)/.exec(setCookie);
  if (match?.[1] === undefined) throw new Error("missing session cookie");
  return match[1];
}

describe("session tRPC procedures", () => {
  it("ensure is a mutation that sets the signed cookie and returns ISO expiresAt", async () => {
    const { caller, responseHeaders } = await setup();
    const result = await caller.session.ensure();

    expect(result.expiresAt).toMatch(/^\d{4}-\d\d-\d\dT.*Z$/);
    const setCookie = responseHeaders.get("set-cookie");
    expect(setCookie).toContain("applysmart_session=");
    expect(setCookie).toContain("HttpOnly");
    expect(setCookie).toContain("SameSite=Lax");
    expect(setCookie).toContain("Path=/");
    expect(setCookie).toContain("Max-Age=86400");
    expect(setCookie).not.toContain("Domain");
    expect(setCookie).not.toContain("Secure");
    expect(verifySignedCookie(cookieValue(responseHeaders), COOKIE_SECRET)).toHaveLength(43);
  });

  it("uses a presented valid cookie and refreshes rather than recreating", async () => {
    const clock = new FakeClock();
    const store = new MemorySessionStore(clock);
    const first = await setup({ clock, store });
    await first.caller.session.ensure();
    const cookie = cookieValue(first.responseHeaders);
    const sid = verifySignedCookie(cookie, COOKIE_SECRET);

    clock.advance(60);
    const second = await setup({ clock, store });
    second.headers.set("cookie", `applysmart_session=${cookie}`);
    await second.caller.session.ensure();
    expect(verifySignedCookie(cookieValue(second.responseHeaders), COOKIE_SECRET)).toBe(sid);
  });

  it("rejects delete input that is missing confirm, false, or has extra fields", async () => {
    const { caller } = await setup();
    await expect(caller.session.delete({} as { confirm: true })).rejects.toThrow();
    await expect(caller.session.delete({ confirm: false as true })).rejects.toThrow();
    await expect(
      caller.session.delete({ confirm: true, extra: 1 } as { confirm: true }),
    ).rejects.toThrow();
  });

  it("delete clears the cookie and reports deleted", async () => {
    const { caller, responseHeaders } = await setup();
    const result = await caller.session.delete({ confirm: true });
    expect(result).toEqual({ status: "deleted" });
    expect(responseHeaders.get("set-cookie")).toContain("Max-Age=0");
  });

  it("delete reports partial with a retry hint when the purge seam throws", async () => {
    const purge: SessionPurgeClient = {
      async purgeSessionBinding() {
        throw new Error("purge unavailable");
      },
    };
    const clock = new FakeClock();
    const store = new MemorySessionStore(clock);
    const first = await setup({ clock, store });
    await first.caller.session.ensure();
    const cookie = cookieValue(first.responseHeaders);

    const second = await setup({ clock, store, purge });
    second.headers.set("cookie", `applysmart_session=${cookie}`);
    const result = await second.caller.session.delete({ confirm: true });
    expect(result).toEqual({ status: "partial", retryAfter: 30 });
  });

  it("query procedures never mutate storage", async () => {
    const { caller, store } = await setup();
    await caller.system.health();
    expect(store.writes).toEqual([]);
  });

  it("maps session storage outages to a typed retryable service error (RV41-SUG-002)", async () => {
    const clock = new FakeClock();
    const failing: SessionStore = {
      async get() {
        throw new SessionStoreUnavailableError();
      },
      async create() {
        throw new SessionStoreUnavailableError();
      },
      async refresh() {
        throw new SessionStoreUnavailableError();
      },
      async delete() {
        throw new SessionStoreUnavailableError();
      },
    };
    const first = await createServerCaller({
      headers: new Headers({ "sec-fetch-site": "same-origin" }),
      responseHeaders: new Headers(),
      env,
      store: failing,
      clock,
      rateLimitStore: new MemoryRateLimitStore(clock),
    });
    let ensured: unknown;
    try {
      await first.session.ensure();
    } catch (error) {
      ensured = error;
    }
    expect(ensured).toMatchObject({
      code: "SERVICE_UNAVAILABLE",
      message: "The service is temporarily unavailable.",
    });
    expect(
      (ensured as { cause?: { retryAfterSeconds?: number } }).cause?.retryAfterSeconds,
    ).toBe(1);
    expect(JSON.stringify(ensured)).not.toContain("Session storage");

    const headers = new Headers({
      "sec-fetch-site": "same-origin",
      cookie: `applysmart_session=${signSessionId("A".repeat(43), COOKIE_SECRET)}`,
    });
    const second = await createServerCaller({
      headers,
      responseHeaders: new Headers(),
      env,
      store: failing,
      clock,
      rateLimitStore: new MemoryRateLimitStore(clock),
    });
    let deleted: unknown;
    try {
      await second.session.delete({ confirm: true });
    } catch (error) {
      deleted = error;
    }
    expect(deleted).toMatchObject({
      code: "SERVICE_UNAVAILABLE",
      message: "The service is temporarily unavailable.",
    });
    expect(
      (deleted as { cause?: { retryAfterSeconds?: number } }).cause?.retryAfterSeconds,
    ).toBe(1);
  });

  it("enforces same-origin before mutating", async () => {
    const allowed = await setup();
    allowed.headers.set("origin", ORIGIN);
    await expect(allowed.caller.session.delete({ confirm: true })).resolves.toEqual({
      status: "deleted",
    });
    expect(allowed.store.writes).toEqual([]);

    const mismatched = await setup();
    mismatched.headers.set("origin", "http://evil.example");
    await expect(mismatched.caller.session.delete({ confirm: true })).rejects.toThrow(
      ORIGIN_REJECTION_MESSAGE,
    );
    expect(mismatched.store.writes).toEqual([]);

    const missing = await setup();
    missing.headers.delete("sec-fetch-site");
    await expect(missing.caller.session.delete({ confirm: true })).rejects.toThrow(
      ORIGIN_REJECTION_MESSAGE,
    );
    expect(missing.store.writes).toEqual([]);
  });
});
