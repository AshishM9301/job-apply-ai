/** User-safe rate-limit errors. No IP, header, bucket, key, or policy detail. */

export class RateLimitRejectedError extends Error {
  readonly retryAfterSeconds: number;

  constructor(retryAfterSeconds: number) {
    super("Too many requests. Try again shortly.");
    this.name = "RateLimitRejectedError";
    this.retryAfterSeconds = Math.max(1, Math.floor(retryAfterSeconds));
  }
}

export class RateLimitUnavailableError extends Error {
  constructor() {
    super("The service is temporarily unavailable.");
    this.name = "RateLimitUnavailableError";
  }
}

export class StagingUnavailableError extends Error {
  constructor() {
    super("Admission staging is temporarily unavailable.");
    this.name = "StagingUnavailableError";
  }
}
