/** Safe Retry-After and status mapping for the tRPC HTTP adapter. */

import { getRetryMetadata } from "@/server/jobs/errors";

export function rateLimitResponseMeta(errors: readonly unknown[] = []): {
  status?: number;
  headers: Headers;
} {
  const headers = new Headers();
  let status: number | undefined;
  for (const error of errors) {
    const cause = (error as { cause?: unknown } | null)?.cause;
    const retry = getRetryMetadata(cause);
    if (retry === undefined) continue;
    headers.set("retry-after", String(retry.retryAfterSeconds));
    status = retry.status;
  }
  return status === undefined ? { headers } : { status, headers };
}
