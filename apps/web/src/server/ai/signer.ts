import { randomBytes } from "node:crypto";
import { getServerEnv } from "@/server/config/env";
import { INTERNAL_HEADERS, signInternalRequest } from "./canonical";

/** User-safe error; never includes the secret or any signing material. */
export class InternalSigningError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "InternalSigningError";
  }
}

export interface InternalRequestHeaders {
  [INTERNAL_HEADERS.timestamp]: string;
  [INTERNAL_HEADERS.nonce]: string;
  [INTERNAL_HEADERS.signature]: string;
  [INTERNAL_HEADERS.requestId]: string;
}

export interface SignerOptions {
  /** Returns Unix seconds; defaults to the wall clock. */
  now?: () => number;
  /** Returns a 22-character base64url nonce; defaults to 16 random bytes. */
  nonce?: () => string;
  /** Returns an opaque request ID; defaults to `req_` + 32 random hex chars. */
  requestId?: () => string;
}

/** 16 random bytes, base64url without padding = 22 characters. */
export function generateNonce(): string {
  return randomBytes(16).toString("base64url");
}

export function generateRequestId(): string {
  return `req_${randomBytes(16).toString("hex")}`;
}

/**
 * Build the four internal headers. No network client, base URL, retries, or
 * I/O at import time; the secret is supplied by the caller.
 */
export function createInternalHeaders(
  secret: string,
  method: string,
  path: string,
  body: Uint8Array,
  options: SignerOptions = {},
): InternalRequestHeaders {
  if (!/^[A-Z]+$/.test(method)) {
    throw new InternalSigningError("The HTTP method must be uppercase.");
  }
  if (path.includes("?") || path.includes("#")) {
    throw new InternalSigningError("Query strings and fragments are not signed on this surface.");
  }
  const timestamp = String(Math.floor((options.now ?? (() => Date.now() / 1000))()));
  const nonce = (options.nonce ?? generateNonce)();
  if (!/^[A-Za-z0-9_-]{22}$/.test(nonce)) {
    throw new InternalSigningError("The nonce is malformed.");
  }
  const signature = signInternalRequest(secret, timestamp, nonce, method, path, body);
  return {
    [INTERNAL_HEADERS.timestamp]: timestamp,
    [INTERNAL_HEADERS.nonce]: nonce,
    [INTERNAL_HEADERS.signature]: signature,
    [INTERNAL_HEADERS.requestId]: (options.requestId ?? generateRequestId)(),
  };
}

/** Read the shared secret from the T-004 config module; never return it in logs. */
export function getInternalSigningSecret(): string {
  const secret = getServerEnv().internalHmacSecret;
  if (secret === null) {
    throw new InternalSigningError("Internal signing is not configured.");
  }
  return secret.reveal();
}
