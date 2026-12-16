/** Safe Retry-After and status mapping for the tRPC HTTP adapter. */

import {
  RateLimitRejectedError,
  RateLimitUnavailableError,
} from "@/server/rate-limit/errors";

export function rateLimitResponseMeta(errors: readonly unknown[] = []): {
  status?: number;
  headers: Headers;
} {
  const headers = new Headers();
  let status: number | undefined;
  for (const error of errors) {
    const cause = (error as { cause?: unknown } | null)?.cause;
    if (cause instanceof RateLimitRejectedError) {
      headers.set("retry-after", String(cause.retryAfterSeconds));
      status = 429;
    } else if (cause instanceof RateLimitUnavailableError) {
      headers.set("retry-after", "1");
      status = 503;
    }
  }
  return status === undefined ? { headers } : { status, headers };
}
