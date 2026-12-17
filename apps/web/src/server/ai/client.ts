/** Server-only signed client for the private AI job API (T-024). */
import type { z } from "zod";
import { getServerEnv } from "@/server/config/env";
import { INTERNAL_HEADERS } from "./canonical";
import {
  HEX64_PATTERN,
  JOB_ID_PATTERN,
  REQUEST_ID_PATTERN,
  errorResponseSchema,
  jobCreatedSchema,
  jobPurgeRequestSchema,
  jobPurgeResponseSchema,
  jobResultSchema,
  jobStatusSchema,
  jobSubmitRequestSchema,
  type JobCreated,
  type JobPurgeResponse,
  type JobResult,
  type JobStatus,
  type JobSubmitRequest,
} from "./contracts";
import { createInternalHeaders, getInternalSigningSecret } from "./signer";

const DEFAULT_AI_INTERNAL_URL = "http://ai:8000";
const DEFAULT_TIMEOUT_MS = 5000;
const MAX_RESPONSE_CHARS = 1_000_000;
const SAFE_ERROR_CODE = /^E_[A-Z_]+$/;

/** Value-free internal-client failure; never carries URLs, secrets, or response text. */
export class InternalAiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly retryAfterSeconds?: number;

  constructor(code: string, status: number, retryAfterSeconds?: number) {
    super("Internal AI request failed.");
    this.name = "InternalAiError";
    this.code = code;
    this.status = status;
    if (retryAfterSeconds !== undefined) {
      this.retryAfterSeconds = retryAfterSeconds;
    }
  }
}

export interface InternalAiClientOptions {
  baseUrl: string;
  secret: string;
  fetchImpl?: typeof fetch;
  now?: () => number;
  nonce?: () => string;
  requestId?: () => string;
  timeoutMs?: number;
}

export interface RequestContextOptions {
  requestId?: string;
}

export function resolveInternalAiBaseUrl(rawValue?: string | null): string {
  const value = (rawValue ?? process.env.APPLYSMART_AI_INTERNAL_URL ?? "").trim();
  if (value === "") {
    const env = getServerEnv();
    if (env.appEnv === "production") {
      throw new InternalAiError("E_UNAVAILABLE", 503);
    }
    return DEFAULT_AI_INTERNAL_URL;
  }
  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    throw new InternalAiError("E_UNAVAILABLE", 503);
  }
  if (
    (parsed.protocol !== "http:" && parsed.protocol !== "https:") ||
    parsed.username !== "" ||
    parsed.password !== "" ||
    parsed.search !== "" ||
    parsed.hash !== "" ||
    (parsed.pathname !== "/" && parsed.pathname !== "")
  ) {
    throw new InternalAiError("E_UNAVAILABLE", 503);
  }
  return `${parsed.protocol}//${parsed.host}`;
}

function parseRetryAfter(header: string | null): number | undefined {
  if (header === null) return undefined;
  const trimmed = header.trim();
  if (!/^\d+$/.test(trimmed)) return undefined;
  const seconds = Number(trimmed);
  if (!Number.isInteger(seconds) || seconds < 1 || seconds > 3600) return undefined;
  return seconds;
}

function statusCodeFallback(status: number): string {
  if (status === 400) return "E_INPUT_INVALID";
  if (status === 401) return "E_UNAUTHORIZED";
  if (status === 403) return "E_FORBIDDEN";
  if (status === 404) return "E_NOT_FOUND";
  if (status === 413) return "E_INPUT_TOO_LARGE";
  if (status === 422) return "E_VALIDATION";
  if (status === 429) return "E_RATE_LIMITED";
  if (status === 503) return "E_UNAVAILABLE";
  return "E_INTERNAL";
}

function safeErrorCode(payload: unknown, status: number): string {
  const parsed = errorResponseSchema.safeParse(payload);
  if (parsed.success && SAFE_ERROR_CODE.test(parsed.data.error.code)) {
    return parsed.data.error.code;
  }
  return statusCodeFallback(status);
}

export class InternalAiClient {
  private readonly baseUrl: string;
  private readonly secret: string;
  private readonly fetchImpl: typeof fetch;
  private readonly now?: () => number;
  private readonly nonce?: () => string;
  private readonly requestIdGenerator?: () => string;
  private readonly timeoutMs: number;

  constructor(options: InternalAiClientOptions) {
    if (options.secret.length === 0) {
      throw new InternalAiError("E_UNAVAILABLE", 503);
    }
    this.baseUrl = resolveInternalAiBaseUrl(options.baseUrl);
    this.secret = options.secret;
    this.fetchImpl = options.fetchImpl ?? fetch;
    this.now = options.now;
    this.nonce = options.nonce;
    this.requestIdGenerator = options.requestId;
    this.timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    if (!Number.isInteger(this.timeoutMs) || this.timeoutMs < 1 || this.timeoutMs > 60000) {
      throw new InternalAiError("E_UNAVAILABLE", 503);
    }
  }

  static fromEnv(fetchImpl?: typeof fetch): InternalAiClient {
    const signingKey = getInternalSigningSecret();
    const baseUrl = resolveInternalAiBaseUrl();
    return new InternalAiClient({
      baseUrl,
      secret: signingKey,
      ...(fetchImpl === undefined ? {} : { fetchImpl }),
    });
  }

  private validatePath(path: string): void {
    if (!path.startsWith("/internal/v1/") || path.includes("?") || path.includes("#")) {
      throw new InternalAiError("E_INPUT_INVALID", 400);
    }
  }

  private validateBinding(binding: string): void {
    if (!HEX64_PATTERN.test(binding)) {
      throw new InternalAiError("E_INPUT_INVALID", 400);
    }
  }

  private validateJobId(jobId: string): void {
    if (!JOB_ID_PATTERN.test(jobId)) {
      throw new InternalAiError("E_INPUT_INVALID", 400);
    }
  }

  private async request<T>(
    method: "GET" | "POST",
    path: string,
    schema: z.ZodType<T>,
    body?: unknown,
    options: RequestContextOptions = {},
  ): Promise<T> {
    this.validatePath(path);
    const bodyBytes =
      body === undefined
        ? new Uint8Array()
        : new TextEncoder().encode(JSON.stringify(body));
    const suppliedRequestId =
      options.requestId !== undefined && REQUEST_ID_PATTERN.test(options.requestId)
        ? options.requestId
        : undefined;
    const headers = createInternalHeaders(this.secret, method, path, bodyBytes, {
      ...(this.now === undefined ? {} : { now: this.now }),
      ...(this.nonce === undefined ? {} : { nonce: this.nonce }),
      ...(suppliedRequestId !== undefined
        ? { requestId: () => suppliedRequestId }
        : this.requestIdGenerator === undefined
          ? {}
          : { requestId: this.requestIdGenerator }),
    });
    const requestHeaders = new Headers({
      [INTERNAL_HEADERS.timestamp]: headers["X-ApplySmart-Timestamp"],
      [INTERNAL_HEADERS.nonce]: headers["X-ApplySmart-Nonce"],
      [INTERNAL_HEADERS.signature]: headers["X-ApplySmart-Signature"],
      [INTERNAL_HEADERS.requestId]: headers["X-Request-ID"],
      Accept: "application/json",
    });
    if (body !== undefined) {
      requestHeaders.set("Content-Type", "application/json");
    }
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), this.timeoutMs);
    let response: Response;
    try {
      response = await this.fetchImpl(`${this.baseUrl}${path}`, {
        method,
        headers: requestHeaders,
        ...(body !== undefined ? { body: bodyBytes } : {}),
        redirect: "error",
        signal: controller.signal,
      });
    } catch {
      throw new InternalAiError("E_UNAVAILABLE", 503);
    } finally {
      clearTimeout(timeout);
    }
    let text: string;
    try {
      text = await response.text();
    } catch {
      throw new InternalAiError("E_UNAVAILABLE", 503);
    }
    if (text.length > MAX_RESPONSE_CHARS) {
      throw new InternalAiError("E_UNAVAILABLE", 503);
    }
    let payload: unknown;
    if (text.length > 0) {
      try {
        payload = JSON.parse(text) as unknown;
      } catch {
        throw new InternalAiError("E_UNAVAILABLE", response.status >= 400 ? response.status : 503);
      }
    }
    if (!response.ok) {
      throw new InternalAiError(
        safeErrorCode(payload, response.status),
        response.status,
        parseRetryAfter(response.headers.get("retry-after")),
      );
    }
    const parsed = schema.safeParse(payload);
    if (!parsed.success) {
      throw new InternalAiError("E_UNAVAILABLE", 503);
    }
    return parsed.data;
  }

  async submitJob(
    input: JobSubmitRequest,
    options: RequestContextOptions = {},
  ): Promise<JobCreated> {
    const payload = jobSubmitRequestSchema.safeParse(input);
    if (!payload.success) throw new InternalAiError("E_INPUT_INVALID", 400);
    return await this.request(
      "POST",
      "/internal/v1/jobs",
      jobCreatedSchema,
      payload.data,
      options,
    );
  }

  async getJobStatus(
    binding: string,
    jobId: string,
    options: RequestContextOptions = {},
  ): Promise<JobStatus> {
    this.validateBinding(binding);
    this.validateJobId(jobId);
    return await this.request(
      "GET",
      `/internal/v1/sessions/${binding}/jobs/${jobId}`,
      jobStatusSchema,
      undefined,
      options,
    );
  }

  async getJobResult(
    binding: string,
    jobId: string,
    options: RequestContextOptions = {},
  ): Promise<JobResult> {
    this.validateBinding(binding);
    this.validateJobId(jobId);
    return await this.request(
      "GET",
      `/internal/v1/sessions/${binding}/jobs/${jobId}/result`,
      jobResultSchema,
      undefined,
      options,
    );
  }

  async cancelJob(
    binding: string,
    jobId: string,
    options: RequestContextOptions = {},
  ): Promise<JobStatus> {
    this.validateBinding(binding);
    this.validateJobId(jobId);
    return await this.request(
      "POST",
      `/internal/v1/jobs/${jobId}/cancel`,
      jobStatusSchema,
      {
        schemaVersion: "1.0.0",
        jobId,
        sessionBinding: binding,
      },
      options,
    );
  }

  async purgeSessionBinding(
    binding: string,
    options: RequestContextOptions = {},
  ): Promise<JobPurgeResponse> {
    this.validateBinding(binding);
    const payload = jobPurgeRequestSchema.safeParse({
      schemaVersion: "1.0.0",
      sessionBinding: binding,
    });
    if (!payload.success) throw new InternalAiError("E_INPUT_INVALID", 400);
    return await this.request(
      "POST",
      `/internal/v1/sessions/${binding}/purge`,
      jobPurgeResponseSchema,
      payload.data,
      options,
    );
  }
}
