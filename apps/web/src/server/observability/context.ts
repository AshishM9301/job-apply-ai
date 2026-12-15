/** Request-scoped correlation context. Server-only; IDs are opaque. */

import { randomBytes } from "node:crypto";
import { isRequestId } from "./redact";

export interface RequestContext {
  requestId: string;
  jobId?: string;
  tool?: string;
  phase?: string;
}

export function generateRequestId(): string {
  return `req_${randomBytes(16).toString("hex")}`;
}

/** Well-formed inbound IDs are reused; malformed ones are replaced silently. */
export function resolveRequestId(candidate: string | null | undefined): string {
  return isRequestId(candidate) ? (candidate as string) : generateRequestId();
}

export function requestContextFromHeaders(
  headers: Headers = new Headers(),
  extra: Partial<Omit<RequestContext, "requestId">> = {},
): RequestContext {
  const context: RequestContext = {
    requestId: resolveRequestId(headers.get("x-request-id")),
  };
  if (extra.jobId !== undefined) context.jobId = extra.jobId;
  if (extra.tool !== undefined) context.tool = extra.tool;
  if (extra.phase !== undefined) context.phase = extra.phase;
  return context;
}

export function withContextFields(
  context: RequestContext,
  extra: Partial<Omit<RequestContext, "requestId">>,
): RequestContext {
  return { ...context, ...extra };
}
