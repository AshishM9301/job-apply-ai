import { describe, expect, it } from "vitest";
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

  it("adds nothing for unrelated or no errors", () => {
    expect(rateLimitResponseMeta([]).status).toBeUndefined();
    const meta = rateLimitResponseMeta([{ cause: new Error("raw 192.0.2.1") }]);
    expect(meta.status).toBeUndefined();
    expect(meta.headers.get("retry-after")).toBeNull();
  });
});
