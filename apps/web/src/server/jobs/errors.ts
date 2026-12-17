/** Safe public error mapping, retry metadata, and view sanitization (T-025). */

import { TRPCError } from "@trpc/server";
import { InternalAiError } from "@/server/ai/client";
import { InternalSigningError } from "@/server/ai/signer";
import {
  RateLimitRejectedError,
  RateLimitUnavailableError,
  StagingUnavailableError,
} from "@/server/rate-limit/errors";
import { SessionStoreUnavailableError } from "@/server/session/types";
import type { PublicJobError } from "./types";

const MAX_RETRY_AFTER_SECONDS = 3600;
const DEFAULT_RETRY_AFTER_SECONDS = 1;

export class SessionExpiredError extends Error {
  constructor() {
    super("Your session expired. Start again.");
    this.name = "SessionExpiredError";
  }
}

/** Fixed, value-free retry cause consumed by the tRPC formatter and HTTP adapter. */
export class RetryableOperationError extends Error {
  readonly retryAfterSeconds: number;
  readonly httpStatus: 429 | 503;

  constructor(retryAfterSeconds: number, httpStatus: 429 | 503) {
    super("Temporary failure.");
    this.name = "RetryableOperationError";
    this.retryAfterSeconds = clampRetryAfter(retryAfterSeconds);
    this.httpStatus = httpStatus;
  }
}

function clampRetryAfter(value: number): number {
  if (!Number.isFinite(value) || value < 1) return DEFAULT_RETRY_AFTER_SECONDS;
  return Math.min(MAX_RETRY_AFTER_SECONDS, Math.floor(value));
}

function retryAfterFromAiError(error: InternalAiError): number | undefined {
  if (error.retryAfterSeconds === undefined) return undefined;
  return clampRetryAfter(error.retryAfterSeconds);
}

export interface RetryMetadata {
  retryAfterSeconds: number;
  status: 429 | 503;
}

/** Retry hint and safe HTTP status for known retryable failures only. */
export function getRetryMetadata(error: unknown): RetryMetadata | undefined {
  if (error instanceof RateLimitRejectedError) {
    return { retryAfterSeconds: clampRetryAfter(error.retryAfterSeconds), status: 429 };
  }
  if (error instanceof RetryableOperationError) {
    return { retryAfterSeconds: error.retryAfterSeconds, status: error.httpStatus };
  }
  if (
    error instanceof RateLimitUnavailableError ||
    error instanceof SessionStoreUnavailableError ||
    error instanceof StagingUnavailableError ||
    error instanceof InternalSigningError
  ) {
    return { retryAfterSeconds: DEFAULT_RETRY_AFTER_SECONDS, status: 503 };
  }
  if (error instanceof InternalAiError) {
    if (error.code === "E_RATE_LIMITED") {
      return {
        retryAfterSeconds:
          retryAfterFromAiError(error) ?? DEFAULT_RETRY_AFTER_SECONDS,
        status: 429,
      };
    }
    if (
      error.code === "E_TIMEOUT" ||
      error.code === "E_UNAVAILABLE" ||
      error.code === "E_INFERENCE_UNAVAILABLE" ||
      error.status >= 500
    ) {
      return {
        retryAfterSeconds:
          retryAfterFromAiError(error) ?? DEFAULT_RETRY_AFTER_SECONDS,
        status: 503,
      };
    }
  }
  return undefined;
}

export function getRetryAfterSeconds(error: unknown): number | undefined {
  return getRetryMetadata(error)?.retryAfterSeconds;
}

const SAFE_HTTP_MESSAGES: Record<string, string> = {
  BAD_REQUEST: "Check the highlighted fields.",
  PAYLOAD_TOO_LARGE: "This document is too large.",
  UNPROCESSABLE_CONTENT: "Check the highlighted fields.",
  UNAUTHORIZED: "Your session expired. Start again.",
  FORBIDDEN: "Request origin was rejected.",
  NOT_FOUND: "This result is no longer available.",
  TOO_MANY_REQUESTS: "Too many requests. Try again shortly.",
  TIMEOUT: "The request took too long.",
  CONFLICT: "The request conflicts with the current job state.",
  PRECONDITION_FAILED: "The request could not be completed yet.",
  SERVICE_UNAVAILABLE: "The service is temporarily unavailable.",
  INTERNAL_SERVER_ERROR: "Something went wrong.",
};

/** Fixed HTTP error message for a standard tRPC code; never driver text. */
export function safePublicErrorMessage(code: string): string {
  return SAFE_HTTP_MESSAGES[code] ?? "Request could not be completed.";
}

function serviceUnavailable(retryAfterSeconds = DEFAULT_RETRY_AFTER_SECONDS): TRPCError {
  return new TRPCError({
    code: "SERVICE_UNAVAILABLE" as "INTERNAL_SERVER_ERROR",
    message: "The service is temporarily unavailable.",
    cause: new RetryableOperationError(retryAfterSeconds, 503),
  });
}

function tooManyRequests(retryAfterSeconds?: number): TRPCError {
  return new TRPCError({
    code: "TOO_MANY_REQUESTS",
    message: "Too many requests. Try again shortly.",
    cause: new RetryableOperationError(
      retryAfterSeconds ?? DEFAULT_RETRY_AFTER_SECONDS,
      429,
    ),
  });
}

function mapInternalAiError(error: InternalAiError): TRPCError {
  const retry = retryAfterFromAiError(error);
  switch (error.code) {
    case "E_INPUT_INVALID":
    case "E_VALIDATION":
      return new TRPCError({
        code: "BAD_REQUEST",
        message: "Check the highlighted fields.",
      });
    case "E_INPUT_TOO_LARGE":
      return new TRPCError({
        code: "PAYLOAD_TOO_LARGE",
        message: "This document is too large.",
      });
    case "E_UNSUPPORTED_DOCUMENT":
      return new TRPCError({
        code: "UNPROCESSABLE_CONTENT",
        message: "Use a text-based PDF or paste the text.",
      });
    case "E_UNSUPPORTED_CLAIM":
      return new TRPCError({
        code: "UNPROCESSABLE_CONTENT",
        message: "Some claims lacked evidence and were removed.",
      });
    case "E_SESSION_EXPIRED":
      return new TRPCError({
        code: "UNAUTHORIZED",
        message: "Your session expired. Start again.",
      });
    case "E_NOT_FOUND":
      return new TRPCError({
        code: "NOT_FOUND",
        message: "This result is no longer available.",
      });
    case "E_RATE_LIMITED":
      return tooManyRequests(retry);
    case "E_CANCELLED":
      return new TRPCError({
        code: "CONFLICT",
        message: "Cancelled.",
      });
    case "E_TIMEOUT":
      return new TRPCError({
        code: "TIMEOUT",
        message: "The request took too long.",
        cause: new RetryableOperationError(retry ?? 1, 503),
      });
    case "E_SCHEMA_INVALID":
      return serviceUnavailable(retry ?? 1);
    case "E_INTERNAL":
      return new TRPCError({
        code: "INTERNAL_SERVER_ERROR",
        message: "Something went wrong.",
      });
    case "E_INFERENCE_UNAVAILABLE":
      return new TRPCError({
        code: "SERVICE_UNAVAILABLE" as "INTERNAL_SERVER_ERROR",
        message: "The AI service is busy. Try again.",
        cause: new RetryableOperationError(retry ?? 1, 503),
      });
    case "E_UNAUTHORIZED":
    case "E_FORBIDDEN":
    case "E_METHOD_NOT_ALLOWED":
    case "E_UNAVAILABLE":
    case "E_HTTP_ERROR":
    default:
      return serviceUnavailable(retry ?? 1);
  }
}

function mapKnownError(error: unknown): TRPCError | null {
  if (error instanceof SessionExpiredError) {
    return new TRPCError({
      code: "UNAUTHORIZED",
      message: "Your session expired. Start again.",
    });
  }
  if (error instanceof SessionStoreUnavailableError) return serviceUnavailable();
  if (error instanceof StagingUnavailableError) return serviceUnavailable();
  if (error instanceof RateLimitUnavailableError) return serviceUnavailable();
  if (error instanceof RateLimitRejectedError) {
    return tooManyRequests(error.retryAfterSeconds);
  }
  if (error instanceof InternalSigningError) return serviceUnavailable();
  if (error instanceof InternalAiError) return mapInternalAiError(error);
  return null;
}

/**
 * Map any thrown value to a stable, value-free public tRPC error. Existing
 * non-internal TRPC errors pass through; internal failures lose their cause.
 */
export function mapPublicError(error: unknown): TRPCError {
  if (error instanceof TRPCError) {
    if (error.code !== "INTERNAL_SERVER_ERROR") return error;
    const mapped = mapKnownError(error.cause);
    if (mapped !== null) return mapped;
    return new TRPCError({
      code: "INTERNAL_SERVER_ERROR",
      message: "Something went wrong.",
    });
  }
  return (
    mapKnownError(error) ??
    new TRPCError({
      code: "INTERNAL_SERVER_ERROR",
      message: "Something went wrong.",
    })
  );
}

export async function runWithPublicError<T>(operation: () => Promise<T>): Promise<T> {
  try {
    return await operation();
  } catch (error) {
    throw mapPublicError(error);
  }
}

const JOB_ERROR_MESSAGES: Record<string, string> = {
  E_INPUT_INVALID: "Check the highlighted fields.",
  E_INPUT_TOO_LARGE: "This document is too large.",
  E_UNSUPPORTED_DOCUMENT: "Use a text-based PDF or paste the text.",
  E_SESSION_EXPIRED: "Your session expired. Start again.",
  E_NOT_FOUND: "This result is no longer available.",
  E_RATE_LIMITED: "Too many requests. Try again shortly.",
  E_INFERENCE_UNAVAILABLE: "The AI service is busy. Try again.",
  E_SCHEMA_INVALID: "The result could not be validated.",
  E_UNSUPPORTED_CLAIM: "Some claims lacked evidence and were removed.",
  E_CANCELLED: "Cancelled.",
  E_TIMEOUT: "The request took too long.",
  E_INTERNAL: "Something went wrong.",
};

/** Never trust the internal error message: return only a fixed taxonomy string. */
export function sanitizeJobError(
  error: { code: string; message?: string } | null | undefined,
): PublicJobError | null {
  if (error === null || error === undefined) return null;
  const message = JOB_ERROR_MESSAGES[error.code];
  if (message === undefined) {
    return { code: "E_INTERNAL", message: "Something went wrong." };
  }
  return { code: error.code, message };
}
