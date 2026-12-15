/** URL and value-shape helpers. Never returns or emits raw values on error. */

import {
  ERROR_CODE_PATTERN,
  JOB_ID_PATTERN,
  LOWER_SNAKE_PATTERN,
  REQUEST_ID_PATTERN,
  STATUSES,
} from "./schema";

/** Keep scheme, host, port, and path; drop userinfo, query, and fragment. */
export function sanitizeUrl(value: string): string | null {
  try {
    const parsed = new URL(value);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    return `${parsed.protocol}//${parsed.host}${parsed.pathname}`;
  } catch {
    return null;
  }
}

export function isRequestId(value: unknown): value is string {
  return typeof value === "string" && REQUEST_ID_PATTERN.test(value);
}

export function isJobId(value: unknown): value is string {
  return typeof value === "string" && JOB_ID_PATTERN.test(value);
}

export function isLowerSnake(value: unknown): value is string {
  return typeof value === "string" && LOWER_SNAKE_PATTERN.test(value);
}

export function isErrorCode(value: unknown): value is string {
  return typeof value === "string" && ERROR_CODE_PATTERN.test(value);
}

export function isStatus(value: unknown): boolean {
  return typeof value === "string" && (STATUSES as readonly string[]).includes(value);
}

export function isNonNegativeNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}
