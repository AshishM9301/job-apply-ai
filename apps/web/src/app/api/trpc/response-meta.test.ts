import { describe, expect, it } from "vitest";
import { InternalAiError } from "@/server/ai/client";
import { RetryableOperationError } from "@/server/jobs/errors";
import {
  RateLimitRejectedError,
  RateLimitUnavailableError,
} from "@/server/rate-limit/errors";
import { rateLimitResponseMeta } from "./response-meta";

describe("rate-limit HTTP response mapping", () => {
  it("sets Retry-After and 429 for rejections", () => {
    const meta = rateLimitResponseMeta([{ cause: new RateLimitRejectedError(17) }]);
    expect(meta.status).toBe(429);
    expect(meta.headers.get("retry-after")).toBe("17");
  });

  it("sets a retryable 503 for store outage", () => {
    const meta = rateLimitResponseMeta([{ cause: new RateLimitUnavailableError() }]);
    expect(meta.status).toBe(503);
    expect(meta.headers.get("retry-after")).toBe("1");
  });

  it("maps mapped job rate-limit and outage errors with bounded retry hints", () => {
    const limited = rateLimitResponseMeta([
      { cause: new RetryableOperationError(7, 429) },
    ]);
    expect(limited.status).toBe(429);
    expect(limited.headers.get("retry-after")).toBe("7");

    const unavailable = rateLimitResponseMeta([
      { cause: new RetryableOperationError(1, 503) },
    ]);
    expect(unavailable.status).toBe(503);
    expect(unavailable.headers.get("retry-after")).toBe("1");

    const aiLimited = rateLimitResponseMeta([
      { cause: new InternalAiError("E_RATE_LIMITED", 429, 12) },
    ]);
    expect(aiLimited.status).toBe(429);
    expect(aiLimited.headers.get("retry-after")).toBe("12");
  });

  it("adds nothing for unrelated or no errors", () => {
    expect(rateLimitResponseMeta([]).status).toBeUndefined();
    const meta = rateLimitResponseMeta([{ cause: new Error("raw 192.0.2.1") }]);
    expect(meta.status).toBeUndefined();
    expect(meta.headers.get("retry-after")).toBeNull();
  });
});
