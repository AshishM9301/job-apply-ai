import { randomBytes } from "node:crypto";

/** 32 bytes = 256 bits, encoded base64url = 43 characters. */
export const SESSION_ID_BYTES = 32;
export const SESSION_ID_LENGTH = 43;

/** Server-generated opaque session ID. Never derived from client input. */
export function createSessionId(): string {
  return randomBytes(SESSION_ID_BYTES).toString("base64url");
}

/** Exact shape check; a malformed value is never accepted as an ID. */
export function isValidSessionId(value: string): boolean {
  return new RegExp(`^[A-Za-z0-9_-]{${SESSION_ID_LENGTH}}$`).test(value);
}
