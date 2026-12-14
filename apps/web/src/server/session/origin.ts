import { TRPCError } from "@trpc/server";

/** Stable, user-safe rejection for every cookie-bearing mutation. */
export const ORIGIN_REJECTION_MESSAGE = "Request origin was rejected.";

/**
 * Same-origin / CSRF check for mutations. An `Origin` header must match the
 * configured public origin exactly (scheme, host, port). If `Origin` is
 * absent, `Sec-Fetch-Site: same-origin` is required. Callers must invoke this
 * before any state change.
 */
export function assertSameOrigin(headers: Headers, publicOrigin: string | null): void {
  const origin = headers.get("origin");
  if (origin !== null) {
    if (publicOrigin === null || origin !== publicOrigin) {
      throw new TRPCError({ code: "FORBIDDEN", message: ORIGIN_REJECTION_MESSAGE });
    }
    return;
  }
  if (headers.get("sec-fetch-site") !== "same-origin") {
    throw new TRPCError({ code: "FORBIDDEN", message: ORIGIN_REJECTION_MESSAGE });
  }
}
