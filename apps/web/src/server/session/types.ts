/**
 * Core session types. This module is server-only and must never be imported
 * from a client component.
 */

/** Injectable clock; `now()` returns epoch seconds. */
export interface Clock {
  now(): number;
}

/** Shape of a `sess:{sid}` Redis hash. Never contains the raw session ID. */
export interface SessionRecord {
  created: number;
  lastSeen: number;
  absoluteExpiry: number;
}

/** Storage seam for session records. Implemented by Redis and in-memory stores. */
export interface SessionStore {
  get(sid: string): Promise<SessionRecord | null>;
  create(sid: string, record: SessionRecord, idleTtl: number): Promise<void>;
  refresh(sid: string, record: SessionRecord, ttl: number): Promise<void>;
  delete(sid: string): Promise<void>;
}

/** Resolved session identity used by ownership checks and future job procedures. */
export interface SessionIdentity {
  sid: string;
  binding: string;
  /** Epoch seconds at which the absolute cap expires. */
  expiresAt: number;
}

/** A loggable-free cookie instruction; attributes are applied by the HTTP layer. */
export interface CookieDirective {
  name: string;
  value: string;
  maxAge: number;
  httpOnly: true;
  secure: boolean;
  sameSite: "lax";
  path: "/";
}

/** Purge seam to the AI service. T-024 supplies the real implementation. */
export interface SessionPurgeClient {
  purgeSessionBinding(
    binding: string,
    context?: { requestId?: string },
  ): Promise<void>;
}

/**
 * User-safe storage failure. Never carries a driver message, URL, key, or ID.
 */
export class SessionStoreUnavailableError extends Error {
  constructor() {
    super("Session storage is temporarily unavailable.");
    this.name = "SessionStoreUnavailableError";
  }
}
