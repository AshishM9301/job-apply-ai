import { afterEach, describe, expect, it, vi } from "vitest";
import { TRPCError } from "@trpc/server";
import { assertSameOrigin, ORIGIN_REJECTION_MESSAGE } from "./origin";
import { deriveSessionBinding, signSessionId, verifySignedCookie } from "./crypto";
import { createSessionId, isValidSessionId } from "./id";
import { requireSessionOwnership, NOT_FOUND_MESSAGE } from "./ownership";
import { LocalNoopPurgeClient } from "./purge";
import { deleteSession, ensureSession, type SessionDeps } from "./service";
import { MemorySessionStore } from "./store";
import {
  SessionStoreUnavailableError,
  type Clock,
  type SessionPurgeClient,
  type SessionStore,
} from "./types";

const COOKIE_SECRET = "synthetic-cookie-secret-0123456789abcdef";
const HMAC_SECRET = "synthetic-internal-hmac-secret-0123456789";
const HMAC_SENTINEL = "SENTINEL-HMAC-DO-NOT-LOG";
const COOKIE_SENTINEL = "SENTINEL-COOKIE-DO-NOT-LOG";
const REDIS_SENTINEL = "redis://SENTINEL-DO-NOT-LOG:6379/0";
const SID_SENTINEL = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";

class FakeClock implements Clock {
  constructor(public seconds: number) {}
  now(): number {
    return this.seconds;
  }
  advance(seconds: number): void {
    this.seconds += seconds;
  }
}

function makeDeps(overrides: Partial<SessionDeps> = {}) {
  const clock = new FakeClock(1_700_000_000);
  const store = new MemorySessionStore(clock);
  const deps: SessionDeps = {
    store,
    clock,
    cookieSecret: COOKIE_SECRET,
    internalHmacSecret: HMAC_SECRET,
    appEnv: "development",
    publicOrigin: "http://127.0.0.1:3000",
    idleTtl: 12 * 3600,
    absoluteTtl: 24 * 3600,
    purge: new LocalNoopPurgeClient(),
    ...overrides,
  };
  return { clock, store, deps };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("session ID and cookie signing", () => {
  it("generates a 256-bit opaque base64url ID", () => {
    const first = createSessionId();
    const second = createSessionId();
    expect(first).toHaveLength(43);
    expect(isValidSessionId(first)).toBe(true);
    expect(Buffer.from(first, "base64url")).toHaveLength(32);
    expect(first).not.toBe(second);
  });

  it("signs and verifies a cookie with constant time comparison", () => {
    const sid = createSessionId();
    const value = signSessionId(sid, COOKIE_SECRET);
    expect(value.split(".")).toHaveLength(2);
    expect(verifySignedCookie(value, COOKIE_SECRET)).toBe(sid);
  });

  it.each([
    ["empty", ""],
    ["unsigned", createSessionId()],
    ["truncated", `${createSessionId()}.abc`],
    ["tampered", `${createSessionId()}.${"A".repeat(43)}`],
    ["extra fields", `${createSessionId()}.${"A".repeat(43)}.extra`],
  ])("rejects a %s cookie value", (_label, value) => {
    expect(verifySignedCookie(value as string, COOKIE_SECRET)).toBeNull();
  });
});

describe("ensureSession", () => {
  it("creates a server-side record and sets the required cookie attributes", async () => {
    const { deps } = makeDeps();
    const result = await ensureSession(deps, null);
    const record = await deps.store.get(result.identity.sid);

    expect(record).not.toBeNull();
    expect(record?.created).toBe(1_700_000_000);
    expect(record?.lastSeen).toBe(1_700_000_000);
    expect(record?.absoluteExpiry).toBe(1_700_000_000 + 24 * 3600);
    expect(result.cookie.name).toBe("applysmart_session");
    expect(result.cookie.httpOnly).toBe(true);
    expect(result.cookie.sameSite).toBe("lax");
    expect(result.cookie.path).toBe("/");
    expect(result.cookie.secure).toBe(false);
    expect(result.cookie.maxAge).toBe(24 * 3600);
    expect("domain" in result.cookie).toBe(false);
    expect(result.identity.sid).toHaveLength(43);
    expect(new Date(result.identity.expiresAt * 1000).toISOString()).toMatch(/Z$/);
  });

  it("sets Secure only in production", async () => {
    const { deps } = makeDeps({ appEnv: "production" });
    const result = await ensureSession(deps, null);
    expect(result.cookie.secure).toBe(true);
  });

  it("refreshes lastSeen but never extends the absolute cap", async () => {
    const { clock, deps } = makeDeps();
    const first = await ensureSession(deps, null);
    const originalExpiry = first.identity.expiresAt;
    const cookie = signSessionId(first.identity.sid, COOKIE_SECRET);

    for (let i = 0; i < 5; i += 1) {
      clock.advance(3600);
      const next = await ensureSession(deps, cookie);
      expect(next.identity.sid).toBe(first.identity.sid);
      expect(next.identity.expiresAt).toBe(originalExpiry);
      const record = await deps.store.get(first.identity.sid);
      expect(record?.lastSeen).toBe(clock.now());
      expect(record?.absoluteExpiry).toBe(originalExpiry);
    }
  });

  it("does not trust a forged, unsigned, tampered, or truncated cookie", async () => {
    const { deps } = makeDeps();
    for (const forged of [
      "",
      createSessionId(),
      `${createSessionId()}.${"A".repeat(43)}`,
      `${createSessionId()}.${"A".repeat(2)}`,
    ]) {
      const result = await ensureSession(deps, forged);
      expect(result.identity.sid).not.toBe(forged);
      expect(isValidSessionId(result.identity.sid)).toBe(true);
    }
  });

  it("creates a fresh session when the record was deleted (no resurrection)", async () => {
    const { deps } = makeDeps();
    const first = await ensureSession(deps, null);
    const cookie = signSessionId(first.identity.sid, COOKIE_SECRET);
    await deps.store.delete(first.identity.sid);

    const second = await ensureSession(deps, cookie);
    expect(second.identity.sid).not.toBe(first.identity.sid);
    expect(await deps.store.get(first.identity.sid)).toBeNull();
  });

  it("treats an expired idle record as absent", async () => {
    const { clock, deps } = makeDeps();
    const first = await ensureSession(deps, null);
    clock.advance(12 * 3600 + 1);
    expect(await deps.store.get(first.identity.sid)).toBeNull();
  });

  it("deletes and replaces a record past its absolute cap", async () => {
    const { clock, deps } = makeDeps();
    const first = await ensureSession(deps, null);
    const cookie = signSessionId(first.identity.sid, COOKIE_SECRET);
    clock.advance(24 * 3600 + 1);

    const second = await ensureSession(deps, cookie);
    expect(second.identity.sid).not.toBe(first.identity.sid);
    expect(await deps.store.get(first.identity.sid)).toBeNull();
  });

  it("returns a user-safe error when storage fails", async () => {
    const broken: SessionStore = {
      async get() {
        throw new Error(`driver failure at ${REDIS_SENTINEL}`);
      },
      async create() {
        throw new Error(`driver failure at ${REDIS_SENTINEL}`);
      },
      async refresh() {
        throw new Error("driver failure");
      },
      async delete() {
        throw new Error("driver failure");
      },
    };
    const { deps } = makeDeps({ store: broken });
    await expect(ensureSession(deps, null)).rejects.toThrow(SessionStoreUnavailableError);
    await expect(ensureSession(deps, null)).rejects.not.toThrow(REDIS_SENTINEL);
  });
});

describe("deleteSession", () => {
  it("removes the record, purges the binding, and clears the cookie", async () => {
    const purged: string[] = [];
    const purge: SessionPurgeClient = {
      async purgeSessionBinding(binding) {
        purged.push(binding);
      },
    };
    const { deps } = makeDeps({ purge });
    const first = await ensureSession(deps, null);
    const cookie = signSessionId(first.identity.sid, COOKIE_SECRET);

    const result = await deleteSession(deps, cookie);
    expect(result.status).toBe("deleted");
    expect(result.cookie.maxAge).toBe(0);
    expect(result.cookie.value).toBe("");
    expect(result.cookie.httpOnly).toBe(true);
    expect(await deps.store.get(first.identity.sid)).toBeNull();
    expect(purged).toEqual([deriveSessionBinding(first.identity.sid, HMAC_SECRET)]);
  });

  it("reports partial and still clears the cookie when the purge seam throws", async () => {
    const purge: SessionPurgeClient = {
      async purgeSessionBinding() {
        throw new Error("purge unavailable");
      },
    };
    const { deps } = makeDeps({ purge });
    const first = await ensureSession(deps, null);

    const result = await deleteSession(deps, signSessionId(first.identity.sid, COOKIE_SECRET));
    expect(result.status).toBe("partial");
    expect(result.retryAfter).toBe(30);
    expect(result.cookie.maxAge).toBe(0);
    expect(await deps.store.get(first.identity.sid)).toBeNull();
  });

  it("is idempotent for an invalid or absent cookie", async () => {
    const { deps } = makeDeps();
    const result = await deleteSession(deps, `${createSessionId()}.${"A".repeat(43)}`);
    expect(result.status).toBe("deleted");
    expect(result.cookie.maxAge).toBe(0);
    expect((deps.store as MemorySessionStore).writes).toEqual([]);
  });

  it("purges AI data for a valid cookie even when the session record is already absent (RV41-SUG-001)", async () => {
    const purged: Array<{ binding: string; requestId?: string }> = [];
    const purge: SessionPurgeClient = {
      async purgeSessionBinding(binding, context) {
        purged.push({
          binding,
          ...(context?.requestId === undefined ? {} : { requestId: context.requestId }),
        });
      },
    };
    const { deps } = makeDeps({ purge });
    const first = await ensureSession(deps, null);
    await deps.store.delete(first.identity.sid);
    const writesBefore = (deps.store as MemorySessionStore).writes.length;

    const result = await deleteSession(
      deps,
      signSessionId(first.identity.sid, COOKIE_SECRET),
      "req_delete_after_idle",
    );
    expect(result.status).toBe("deleted");
    expect(result.cookie.maxAge).toBe(0);
    expect(purged).toEqual([
      {
        binding: deriveSessionBinding(first.identity.sid, HMAC_SECRET),
        requestId: "req_delete_after_idle",
      },
    ]);
    expect((deps.store as MemorySessionStore).writes.length).toBe(writesBefore);
  });

  it("reports partial when a valid-cookie purge fails even if the record is absent", async () => {
    const purge: SessionPurgeClient = {
      async purgeSessionBinding() {
        throw new Error("purge unavailable");
      },
    };
    const { deps } = makeDeps({ purge });
    const first = await ensureSession(deps, null);
    await deps.store.delete(first.identity.sid);
    const result = await deleteSession(
      deps,
      signSessionId(first.identity.sid, COOKIE_SECRET),
    );
    expect(result.status).toBe("partial");
    expect(result.retryAfter).toBe(30);
    expect(result.cookie.maxAge).toBe(0);
  });
});

describe("binding and ownership", () => {
  it("derives a deterministic one-way binding that never reveals the raw ID", () => {
    const sid = createSessionId();
    const binding = deriveSessionBinding(sid, HMAC_SECRET);
    expect(binding).toMatch(/^[0-9a-f]{64}$/);
    expect(binding).not.toBe(sid);
    expect(binding).not.toContain(sid);
    expect(deriveSessionBinding(sid, HMAC_SECRET)).toBe(binding);
    expect(deriveSessionBinding(sid, null)).not.toBe(binding);
    expect(deriveSessionBinding(sid, null)).not.toContain(sid);
  });

  it("accepts the owning session", () => {
    const binding = deriveSessionBinding(createSessionId(), HMAC_SECRET);
    expect(requireSessionOwnership(binding, binding)).toEqual({ ok: true, binding });
  });

  it("separates two real sessions created by ensureSession", async () => {
    const firstDeps = makeDeps();
    const secondDeps = makeDeps();
    const first = await ensureSession(firstDeps.deps, null);
    const second = await ensureSession(secondDeps.deps, null);

    expect(first.identity.sid).not.toBe(second.identity.sid);
    expect(first.identity.binding).not.toBe(second.identity.binding);
    expect(() =>
      requireSessionOwnership(first.identity.binding, first.identity.binding),
    ).not.toThrow();
    expect(() =>
      requireSessionOwnership(first.identity.binding, second.identity.binding),
    ).toThrow(NOT_FOUND_MESSAGE);
  });

  it("returns an indistinguishable NOT_FOUND for foreign and missing resources", () => {
    const owner = deriveSessionBinding(createSessionId(), HMAC_SECRET);
    const foreign = deriveSessionBinding(createSessionId(), HMAC_SECRET);
    const describeError = (fn: () => unknown) => {
      try {
        fn();
      } catch (error) {
        expect(error).toBeInstanceOf(TRPCError);
        const trpcError = error as TRPCError;
        return { code: trpcError.code, message: trpcError.message };
      }
      throw new Error("expected a TRPCError");
    };
    expect(describeError(() => requireSessionOwnership(owner, foreign))).toEqual({
      code: "NOT_FOUND",
      message: NOT_FOUND_MESSAGE,
    });
    expect(describeError(() => requireSessionOwnership(owner, null))).toEqual({
      code: "NOT_FOUND",
      message: NOT_FOUND_MESSAGE,
    });
    expect(describeError(() => requireSessionOwnership(null, owner))).toEqual({
      code: "NOT_FOUND",
      message: NOT_FOUND_MESSAGE,
    });
  });
});

describe("origin guard", () => {
  const origin = "http://127.0.0.1:3000";

  it("allows an exactly matching Origin", () => {
    expect(() => assertSameOrigin(new Headers({ origin }), origin)).not.toThrow();
  });

  it("rejects a mismatched Origin before any state change", () => {
    expect(() =>
      assertSameOrigin(new Headers({ origin: "http://evil.example" }), origin),
    ).toThrow(ORIGIN_REJECTION_MESSAGE);
  });

  it("allows a missing Origin only with Sec-Fetch-Site: same-origin", () => {
    expect(() =>
      assertSameOrigin(new Headers({ "sec-fetch-site": "same-origin" }), origin),
    ).not.toThrow();
  });

  it("rejects a missing Origin without same-origin fetch metadata", () => {
    expect(() => assertSameOrigin(new Headers(), origin)).toThrow(ORIGIN_REJECTION_MESSAGE);
    expect(() =>
      assertSameOrigin(new Headers({ "sec-fetch-site": "cross-site" }), origin),
    ).toThrow(ORIGIN_REJECTION_MESSAGE);
  });

  it("rejects an Origin when no public origin is configured", () => {
    expect(() => assertSameOrigin(new Headers({ origin }), null)).toThrow(
      ORIGIN_REJECTION_MESSAGE,
    );
  });
});

describe("log and error sentinels", () => {
  it("never logs or throws a session ID, cookie value, HMAC secret, or Redis URL", async () => {
    const logs: string[] = [];
    vi.spyOn(console, "info").mockImplementation((...args) => logs.push(args.join(" ")));
    vi.spyOn(console, "warn").mockImplementation((...args) => logs.push(args.join(" ")));
    vi.spyOn(console, "error").mockImplementation((...args) => logs.push(args.join(" ")));

    const brokenStore: SessionStore = {
      async get() {
        throw new Error(REDIS_SENTINEL);
      },
      async create() {
        throw new Error(REDIS_SENTINEL);
      },
      async refresh() {
        throw new Error(REDIS_SENTINEL);
      },
      async delete() {
        throw new Error(REDIS_SENTINEL);
      },
    };
    const { deps } = makeDeps({
      store: brokenStore,
      cookieSecret: HMAC_SENTINEL,
      internalHmacSecret: COOKIE_SENTINEL,
    });
    let thrown = "";
    try {
      await ensureSession(deps, signSessionId(SID_SENTINEL, HMAC_SENTINEL));
    } catch (error) {
      thrown = (error as Error).message;
    }
    expect(thrown).toBe(new SessionStoreUnavailableError().message);

    const combined = [...logs, thrown].join("\n");
    expect(combined).not.toContain(REDIS_SENTINEL);
    expect(combined).not.toContain(SID_SENTINEL);
    expect(combined).not.toContain(COOKIE_SENTINEL);
    expect(combined).not.toContain(HMAC_SENTINEL);
  });
});
