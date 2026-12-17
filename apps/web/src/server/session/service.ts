import type { AppEnv } from "@/server/config/env";
import { buildCookieDirective, clearCookieDirective, SESSION_COOKIE_NAME } from "./cookie";
import { deriveSessionBinding, signSessionId, verifySignedCookie } from "./crypto";
import { createSessionId } from "./id";
import {
  SessionStoreUnavailableError,
  type Clock,
  type CookieDirective,
  type SessionIdentity,
  type SessionPurgeClient,
  type SessionRecord,
  type SessionStore,
} from "./types";

/** Never let a driver message, key, URL, or ID escape the storage layer. */
async function safeStoreCall<T>(operation: () => Promise<T>): Promise<T> {
  try {
    return await operation();
  } catch (error) {
    if (error instanceof SessionStoreUnavailableError) throw error;
    throw new SessionStoreUnavailableError();
  }
}

export interface SessionDeps {
  store: SessionStore;
  clock: Clock;
  cookieSecret: string;
  internalHmacSecret: string | null;
  appEnv: AppEnv;
  publicOrigin: string | null;
  idleTtl: number;
  absoluteTtl: number;
  purge: SessionPurgeClient;
  requestId?: string;
}

export interface EnsureResult {
  identity: SessionIdentity;
  cookie: CookieDirective;
}

export interface DeleteResult {
  status: "deleted" | "partial";
  retryAfter?: number;
  cookie: CookieDirective;
}

/**
 * Resolve a session from a signed cookie or create a new one. A cookie with a
 * bad signature, missing record, or expired absolute cap is never trusted: a
 * fresh server-generated ID replaces it (session-fixation defense).
 */
export async function ensureSession(
  deps: SessionDeps,
  cookieValue: string | null,
): Promise<EnsureResult> {
  const now = deps.clock.now();
  let sid = cookieValue === null ? null : verifySignedCookie(cookieValue, deps.cookieSecret);
  let record: SessionRecord | null =
    sid === null ? null : await safeStoreCall(() => deps.store.get(sid as string));

  if (record !== null && record.absoluteExpiry <= now) {
    if (sid !== null) await safeStoreCall(() => deps.store.delete(sid as string));
    record = null;
    sid = null;
  }

  if (sid === null || record === null) {
    const newSid = createSessionId();
    const newRecord: SessionRecord = {
      created: now,
      lastSeen: now,
      absoluteExpiry: now + deps.absoluteTtl,
    };
    await safeStoreCall(() =>
      deps.store.create(newSid, newRecord, Math.min(deps.idleTtl, deps.absoluteTtl)),
    );
    sid = newSid;
    record = newRecord;
  } else {
    const refreshed: SessionRecord = { ...record, lastSeen: now };
    const remaining = Math.max(0, refreshed.absoluteExpiry - now);
    await safeStoreCall(() =>
      deps.store.refresh(sid as string, refreshed, Math.min(deps.idleTtl, remaining)),
    );
    record = refreshed;
  }

  const binding = deriveSessionBinding(sid, deps.internalHmacSecret);
  const remaining = Math.max(0, record.absoluteExpiry - now);
  return {
    identity: { sid, binding, expiresAt: record.absoluteExpiry },
    cookie: buildCookieDirective(signSessionId(sid, deps.cookieSecret), remaining, deps.appEnv),
  };
}

/**
 * Delete the session record, invoke the purge seam, and expire the cookie.
 * A failing purge yields `partial` (TTL remains the backstop) but the cookie
 * is cleared in every case.
 */
export async function deleteSession(
  deps: SessionDeps,
  cookieValue: string | null,
  requestId?: string,
): Promise<DeleteResult> {
  const sid = cookieValue === null ? null : verifySignedCookie(cookieValue, deps.cookieSecret);
  let status: "deleted" | "partial" = "deleted";
  let retryAfter: number | undefined;

  if (sid !== null) {
    const record = await safeStoreCall(() => deps.store.get(sid as string));
    if (record !== null) {
      await safeStoreCall(() => deps.store.delete(sid as string));
    }
    // RV41-SUG-001: a valid signed cookie triggers purge even when the session
    // record already expired or was removed; the binding is derived from sid.
    const binding = deriveSessionBinding(sid, deps.internalHmacSecret);
    try {
      await deps.purge.purgeSessionBinding(binding, {
        requestId: requestId ?? deps.requestId,
      });
    } catch {
      status = "partial";
      retryAfter = 30;
    }
  }

  return {
    status,
    ...(retryAfter === undefined ? {} : { retryAfter }),
    cookie: clearCookieDirective(deps.appEnv),
  };
}

/** Cookie name shared by the HTTP layer and tests. */
export { SESSION_COOKIE_NAME };
