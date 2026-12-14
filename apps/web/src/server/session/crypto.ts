import { createHmac, timingSafeEqual } from "node:crypto";
import { isValidSessionId } from "./id";

/**
 * Development-only fallbacks. Production configuration requires
 * `APPLYSMART_SESSION_COOKIE_SECRET` and `APPLYSMART_INTERNAL_HMAC_SECRET`, so
 * these constants are never used in production. They are explicit, documented
 * placeholders — not real credentials — and are never logged or returned.
 */
export const DEV_COOKIE_SIGNING_KEY =
  "applysmart-development-only-cookie-signing-key-not-for-production";
export const DEV_BINDING_KEY =
  "applysmart-development-only-session-binding-key-not-for-production";

const SIGNATURE_LENGTH = 43;

function hmacBase64url(key: string, value: string): string {
  return createHmac("sha256", key).update(value).digest("base64url");
}

/** Constant-time comparison of two equal-purpose text values. */
export function safeEqualText(a: string, b: string): boolean {
  const left = Buffer.from(a);
  const right = Buffer.from(b);
  if (left.length !== right.length) return false;
  return timingSafeEqual(left, right);
}

/** Cookie value: `<sid>.<base64url(HMAC-SHA256(secret, sid))>`. */
export function signSessionId(sid: string, secret: string): string {
  return `${sid}.${hmacBase64url(secret, sid)}`;
}

/**
 * Parse and verify a signed cookie. A malformed, forged, unsigned, or tampered
 * value returns null; the presented ID is never trusted or echoed.
 */
export function verifySignedCookie(value: string | null, secret: string): string | null {
  if (value === null || typeof value !== "string") return null;
  const parts = value.split(".");
  if (parts.length !== 2) return null;
  const sid = parts[0];
  const signature = parts[1];
  if (sid === undefined || signature === undefined) return null;
  if (!isValidSessionId(sid)) return null;
  if (!new RegExp(`^[A-Za-z0-9_-]{${SIGNATURE_LENGTH}}$`).test(signature)) return null;
  const expected = hmacBase64url(secret, sid);
  return safeEqualText(signature, expected) ? sid : null;
}

/**
 * One-way session binding for ownership and AI-facing payloads:
 * `HMAC-SHA256(internalHmacSecret, sid)` as lowercase hex. The raw session ID
 * never appears in the result. With no secret (development only), an explicit
 * development key is used; production config requires the real secret.
 */
export function deriveSessionBinding(sid: string, internalHmacSecret: string | null): string {
  const key = internalHmacSecret ?? DEV_BINDING_KEY;
  return createHmac("sha256", key).update(sid).digest("hex");
}
