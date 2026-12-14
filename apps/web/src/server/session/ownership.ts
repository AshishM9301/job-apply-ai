import { TRPCError } from "@trpc/server";
import { safeEqualText } from "./crypto";

/** Identical message for a missing resource and a foreign resource. */
export const NOT_FOUND_MESSAGE = "Not found.";

export interface OwnershipResult {
  ok: true;
  binding: string;
}

/**
 * Single ownership gate for every future `job.*` procedure: pass the current
 * session's one-way binding and the resource's owner binding. Absent, expired,
 * or foreign resources all produce the same non-enumerating `NOT_FOUND`.
 */
export function requireSessionOwnership(
  sessionBinding: string | null,
  resourceOwnerBinding: string | null,
): OwnershipResult {
  if (sessionBinding === null || resourceOwnerBinding === null) {
    throw new TRPCError({ code: "NOT_FOUND", message: NOT_FOUND_MESSAGE });
  }
  if (!safeEqualText(sessionBinding, resourceOwnerBinding)) {
    throw new TRPCError({ code: "NOT_FOUND", message: NOT_FOUND_MESSAGE });
  }
  return { ok: true, binding: sessionBinding };
}
