/** Active anonymous-session resolution for public job procedures (T-025). */

import { readCookieHeader, SESSION_COOKIE_NAME } from "@/server/session/cookie";
import { deriveSessionBinding, verifySignedCookie } from "@/server/session/crypto";
import type { SessionDeps } from "@/server/session/service";
import { SessionStoreUnavailableError } from "@/server/session/types";
import { SessionExpiredError } from "./errors";

export interface ActiveSession {
  sid: string;
  binding: string;
  expiresAt: number;
}

/**
 * Resolve an existing active session without creating or refreshing one.
 * Foreign, malformed, missing, and expired cookies are indistinguishable.
 */
export async function requireActiveSession(
  deps: SessionDeps,
  headers: Headers,
  now: number,
): Promise<ActiveSession> {
  const cookie = readCookieHeader(headers, SESSION_COOKIE_NAME);
  const sid = cookie === null ? null : verifySignedCookie(cookie, deps.cookieSecret);
  if (sid === null) throw new SessionExpiredError();
  let record;
  try {
    record = await deps.store.get(sid);
  } catch (error) {
    if (error instanceof SessionStoreUnavailableError) throw error;
    throw new SessionStoreUnavailableError();
  }
  if (record === null || record.absoluteExpiry <= now) {
    throw new SessionExpiredError();
  }
  return {
    sid,
    binding: deriveSessionBinding(sid, deps.internalHmacSecret),
    expiresAt: record.absoluteExpiry,
  };
}
