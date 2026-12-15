/** Fixed log allowlist and value shapes. Nothing outside this file is loggable. */

export const LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"] as const;
export type LogLevel = (typeof LOG_LEVELS)[number];

export const EVENT_NAMES = [
  "config.loaded",
  "config.invalid",
  "trpc.error",
  "http.request",
] as const;
export type EventName = (typeof EVENT_NAMES)[number];

export const STATUSES = [
  "ok",
  "error",
  "development",
  "test",
  "production",
  "ready",
  "not_ready",
  "2xx",
  "3xx",
  "4xx",
  "5xx",
] as const;

export const COUNT_KEYS = [
  "missingProductionRequired",
  "sessionIdleTtl",
  "sessionAbsoluteTtl",
  "resultRetention",
  "rateLimitSessionDaily",
  "droppedFields",
  "requests",
  "errors",
  "inferenceTimeoutSeconds",
  "jobDeadlineSeconds",
  "inferenceMaxRetries",
  "inferenceRetryBackoffMs",
  "inferenceContextTokens",
  "inferenceMaxOutputTokens",
  "inferenceHealthTimeoutSeconds",
  "redisConfigured",
  "hmacConfigured",
] as const;

export const ALLOWED_FIELD_KEYS = [
  "requestId",
  "jobId",
  "tool",
  "phase",
  "durationMs",
  "status",
  "errorCode",
  "counts",
] as const;

export const SERVICE = "web" as const;

export const REQUEST_ID_PATTERN = /^[A-Za-z0-9_-]{8,64}$/;
export const JOB_ID_PATTERN = /^job_[A-Za-z0-9_-]{16,54}$/;
export const LOWER_SNAKE_PATTERN = /^[a-z][a-z0-9_]*$/;
export const ERROR_CODE_PATTERN = /^E_[A-Z_]+$/;

export type Counts = Partial<Record<(typeof COUNT_KEYS)[number], number>>;

export interface LogFields {
  requestId?: string;
  jobId?: string;
  tool?: string;
  phase?: string;
  durationMs?: number;
  status?: (typeof STATUSES)[number];
  errorCode?: string;
  counts?: Counts;
}

export interface SafeLogEvent {
  ts: string;
  level: LogLevel;
  service: typeof SERVICE;
  event: EventName;
  requestId?: string;
  jobId?: string;
  tool?: string;
  phase?: string;
  durationMs?: number;
  status?: (typeof STATUSES)[number];
  errorCode?: string;
  counts?: Counts;
}
