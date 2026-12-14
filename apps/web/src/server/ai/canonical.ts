import { createHash, createHmac } from "node:crypto";

/** Exact internal header names shared with the AI service (T-009). */
export const INTERNAL_HEADERS = {
  timestamp: "X-ApplySmart-Timestamp",
  nonce: "X-ApplySmart-Nonce",
  signature: "X-ApplySmart-Signature",
  requestId: "X-Request-ID",
} as const;

/**
 * Canonical signing string:
 * timestamp\nnounce\nMETHOD\npath\nlowercase_hex(SHA-256(raw_body))
 *
 * `path` is the request path only: no query string and no fragment. Query
 * parameters are not covered by this surface, so callers must not use them.
 */
export function pathOnly(path: string): string {
  const query = path.indexOf("?");
  const fragment = path.indexOf("#");
  const cut = [query, fragment].filter((index) => index >= 0);
  return cut.length === 0 ? path : path.slice(0, Math.min(...cut));
}

/** SHA-256 of the exact bytes supplied; an empty body hashes the empty string. */
export function hashBody(body: Uint8Array): string {
  return createHash("sha256").update(body).digest("hex");
}

export function buildCanonicalString(
  timestamp: string,
  nonce: string,
  method: string,
  path: string,
  body: Uint8Array,
): string {
  // `method` is used exactly as supplied; callers pass the uppercase HTTP
  // method, as the AI middleware does.
  return [timestamp, nonce, method, pathOnly(path), hashBody(body)].join("\n");
}

export function signCanonical(secret: string, canonical: string): string {
  return createHmac("sha256", secret).update(canonical).digest("hex");
}

/** Compute the lowercase hex signature for one internal request. */
export function signInternalRequest(
  secret: string,
  timestamp: string,
  nonce: string,
  method: string,
  path: string,
  body: Uint8Array,
): string {
  return signCanonical(secret, buildCanonicalString(timestamp, nonce, method, path, body));
}
