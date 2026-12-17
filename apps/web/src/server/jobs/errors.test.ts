import { describe, expect, it } from "vitest";
import { TRPCError } from "@trpc/server";
import { InternalAiError } from "@/server/ai/client";
import { InternalSigningError } from "@/server/ai/signer";
import {
  RateLimitRejectedError,
  RateLimitUnavailableError,
  StagingUnavailableError,
} from "@/server/rate-limit/errors";
import { SessionStoreUnavailableError } from "@/server/session/types";
import {
  RetryableOperationError,
  SessionExpiredError,
  getRetryAfterSeconds,
  getRetryMetadata,
  mapPublicError,
  safePublicErrorMessage,
  sanitizeJobError,
} from "./errors";

function mapped(error: unknown): TRPCError {
  return mapPublicError(error);
}

describe("public control-plane error mapping", () => {
  it("maps every internal code to a stable safe public code", () => {
    const cases: Array<[string, number, string]> = [
      ["E_INPUT_INVALID", 400, "BAD_REQUEST"],
      ["E_VALIDATION", 422, "BAD_REQUEST"],
      ["E_INPUT_TOO_LARGE", 413, "PAYLOAD_TOO_LARGE"],
      ["E_UNSUPPORTED_DOCUMENT", 422, "UNPROCESSABLE_CONTENT"],
      ["E_UNSUPPORTED_CLAIM", 422, "UNPROCESSABLE_CONTENT"],
      ["E_SESSION_EXPIRED", 401, "UNAUTHORIZED"],
      ["E_NOT_FOUND", 404, "NOT_FOUND"],
      ["E_CANCELLED", 409, "CONFLICT"],
      ["E_TIMEOUT", 408, "TIMEOUT"],
      ["E_SCHEMA_INVALID", 503, "SERVICE_UNAVAILABLE"],
      ["E_INTERNAL", 500, "INTERNAL_SERVER_ERROR"],
      ["E_INFERENCE_UNAVAILABLE", 503, "SERVICE_UNAVAILABLE"],
      ["E_UNAUTHORIZED", 401, "SERVICE_UNAVAILABLE"],
      ["E_FORBIDDEN", 403, "SERVICE_UNAVAILABLE"],
      ["E_METHOD_NOT_ALLOWED", 405, "SERVICE_UNAVAILABLE"],
      ["E_UNAVAILABLE", 503, "SERVICE_UNAVAILABLE"],
      ["E_HTTP_ERROR", 500, "SERVICE_UNAVAILABLE"],
    ];
    for (const [internalCode, status, expected] of cases) {
      const result = mapped(new InternalAiError(internalCode, status));
      expect(result.code, internalCode).toBe(expected);
      expect(result.message).not.toContain("redis://");
      expect(result.message).not.toContain("SENTINEL");
    }
  });

  it("maps rate limits with bounded retry hints and safe messages", () => {
    const limited = mapped(new InternalAiError("E_RATE_LIMITED", 429, 7));
    expect(limited.code).toBe("TOO_MANY_REQUESTS");
    expect(limited.message).toBe("Too many requests. Try again shortly.");
    expect(getRetryMetadata(limited.cause)).toEqual({ retryAfterSeconds: 7, status: 429 });

    const missingHint = mapped(new InternalAiError("E_RATE_LIMITED", 429));
    expect(getRetryAfterSeconds(missingHint.cause)).toBe(1);
    expect(getRetryMetadata(new RateLimitRejectedError(17))).toEqual({
      retryAfterSeconds: 17,
      status: 429,
    });
  });

  it("maps storage and signing outages to retryable service-unavailable errors", () => {
    for (const error of [
      new SessionStoreUnavailableError(),
      new StagingUnavailableError(),
      new RateLimitUnavailableError(),
      new InternalSigningError("Internal signing is not configured."),
    ]) {
      const result = mapped(error);
      expect(result.code).toBe("SERVICE_UNAVAILABLE");
      expect(result.message).toBe("The service is temporarily unavailable.");
      expect(getRetryMetadata(result.cause)).toEqual({
        retryAfterSeconds: 1,
        status: 503,
      });
    }
  });

  it("maps session expiry, missing/foreign jobs, and unknown failures safely", () => {
    const expired = mapped(new SessionExpiredError());
    expect(expired.code).toBe("UNAUTHORIZED");
    expect(expired.message).toBe("Your session expired. Start again.");

    const notFound = mapped(new InternalAiError("E_NOT_FOUND", 404));
    expect(notFound.code).toBe("NOT_FOUND");
    expect(notFound.message).toBe("This result is no longer available.");

    const unknown = mapped(new Error("SENTINEL_INTERNAL_DETAIL"));
    expect(unknown.code).toBe("INTERNAL_SERVER_ERROR");
    expect(unknown.message).toBe("Something went wrong.");
    expect(unknown.cause).toBeUndefined();
    expect(JSON.stringify(unknown)).not.toContain("SENTINEL_INTERNAL_DETAIL");
  });

  it("preserves safe existing TRPC errors and strips raw internal causes", () => {
    const existing = new TRPCError({ code: "FORBIDDEN", message: "Request origin was rejected." });
    expect(mapped(existing)).toBe(existing);

    const wrapped = new TRPCError({
      code: "INTERNAL_SERVER_ERROR",
      message: "raw SENTINEL",
      cause: new SessionStoreUnavailableError(),
    });
    const mappedWrapped = mapped(wrapped);
    expect(mappedWrapped.code).toBe("SERVICE_UNAVAILABLE");
    expect(mappedWrapped.cause).toBeInstanceOf(RetryableOperationError);

    const rawWrapped = new TRPCError({
      code: "INTERNAL_SERVER_ERROR",
      message: "raw SENTINEL",
      cause: new Error("SENTINEL_CAUSE"),
    });
    const safe = mapped(rawWrapped);
    expect(safe.code).toBe("INTERNAL_SERVER_ERROR");
    expect(safe.message).toBe("Something went wrong.");
    expect(safe.cause).toBeUndefined();
  });

  it("sanitizes internal job error views using only fixed taxonomy messages", () => {
    expect(sanitizeJobError(null)).toBeNull();
    expect(sanitizeJobError({ code: "E_CANCELLED", message: "SENTINEL_RAW" })).toEqual({
      code: "E_CANCELLED",
      message: "Cancelled.",
    });
    expect(sanitizeJobError({ code: "E_UNKNOWN", message: "SENTINEL_RAW" })).toEqual({
      code: "E_INTERNAL",
      message: "Something went wrong.",
    });
  });

  it("provides fixed HTTP messages and bounded retry metadata", () => {
    expect(safePublicErrorMessage("TOO_MANY_REQUESTS")).toBe(
      "Too many requests. Try again shortly.",
    );
    expect(safePublicErrorMessage("SERVICE_UNAVAILABLE")).toBe(
      "The service is temporarily unavailable.",
    );
    expect(safePublicErrorMessage("UNKNOWN")).toBe("Request could not be completed.");
    expect(getRetryMetadata(new RetryableOperationError(0, 503))).toEqual({
      retryAfterSeconds: 1,
      status: 503,
    });
    expect(getRetryMetadata(new RetryableOperationError(99999, 429))).toEqual({
      retryAfterSeconds: 3600,
      status: 429,
    });
    expect(getRetryMetadata(new Error("no hint"))).toBeUndefined();
  });
});
