/** Sanitized client error payloads: code and request ID only. */

import { generateRequestId, resolveRequestId } from "./context";
import { isRequestId } from "./redact";

export interface SafeErrorPayload {
  code: string;
  requestId: string;
}

const CLIENT_CODES = new Set([
  "PARSE_ERROR",
  "BAD_REQUEST",
  "UNAUTHORIZED",
  "FORBIDDEN",
  "NOT_FOUND",
  "METHOD_NOT_SUPPORTED",
  "TIMEOUT",
  "CONFLICT",
  "PRECONDITION_FAILED",
  "PAYLOAD_TOO_LARGE",
  "UNPROCESSABLE_CONTENT",
  "TOO_MANY_REQUESTS",
  "SERVICE_UNAVAILABLE",
  "CLIENT_CLOSED_REQUEST",
  "INTERNAL_SERVER_ERROR",
]);

const LOG_CODES: Record<string, string> = {
  PARSE_ERROR: "E_INPUT_INVALID",
  BAD_REQUEST: "E_INPUT_INVALID",
  UNAUTHORIZED: "E_UNAUTHORIZED",
  FORBIDDEN: "E_FORBIDDEN",
  NOT_FOUND: "E_NOT_FOUND",
  METHOD_NOT_SUPPORTED: "E_METHOD_NOT_ALLOWED",
  TIMEOUT: "E_TIMEOUT",
  PAYLOAD_TOO_LARGE: "E_INPUT_TOO_LARGE",
  UNPROCESSABLE_CONTENT: "E_VALIDATION",
  TOO_MANY_REQUESTS: "E_RATE_LIMITED",
  SERVICE_UNAVAILABLE: "E_SERVICE_UNAVAILABLE",
};

/** No message, stack, path, hostname, header, or body field can be returned. */
export function toSafeErrorPayload(errorCode: string, requestId?: string): SafeErrorPayload {
  const code = CLIENT_CODES.has(errorCode) ? errorCode : "INTERNAL_SERVER_ERROR";
  const safeRequestId = isRequestId(requestId)
    ? (requestId as string)
    : requestId === undefined
      ? generateRequestId()
      : resolveRequestId(requestId);
  return { code, requestId: safeRequestId };
}

/** Log-side code always matches `^E_[A-Z_]+$`; never an error message. */
export function toLogErrorCode(errorCode: string): string {
  return LOG_CODES[errorCode] ?? "E_INTERNAL";
}
