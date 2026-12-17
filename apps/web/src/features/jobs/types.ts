/** Client-safe public job DTOs and polling contracts (T-025). */

export const JOB_STATE_VALUES = [
  "queued",
  "running",
  "succeeded",
  "failed",
  "cancelled",
  "expired",
] as const;
export type JobStateValue = (typeof JOB_STATE_VALUES)[number];

export interface JobErrorView {
  code: string;
  message: string;
}

export interface JobStatusView {
  schemaVersion: "1.0.0";
  jobId: string;
  tool: string;
  status: JobStateValue;
  progress: number;
  phase: string | null;
  createdAt: string;
  updatedAt: string;
  expiresAt: string | null;
  warnings: string[];
  error: JobErrorView | null;
}

export interface JobUsageView {
  inputTokens: number;
  outputTokens: number;
  llmCalls: number;
  retries: number;
  durationMs: number;
}

export interface JobResultView {
  schemaVersion: "1.0.0";
  jobId: string;
  tool: string;
  result: Record<string, unknown>;
  warnings: string[];
  usage: JobUsageView;
}

export interface JobPollingError {
  code: string;
  message: string;
  retryable: boolean;
  requestId?: string;
  retryAfterSeconds?: number;
}

export interface JobPollingClient {
  getStatus(jobId: string): Promise<JobStatusView>;
  getResult(jobId: string): Promise<JobResultView>;
  cancel(jobId: string): Promise<JobStatusView>;
}

export interface JobPollingScheduler {
  setTimeout(callback: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
  now(): number;
}

export const TERMINAL_JOB_STATES: readonly JobStateValue[] = [
  "succeeded",
  "failed",
  "cancelled",
  "expired",
];

export function isTerminalJobState(value: JobStateValue): boolean {
  return TERMINAL_JOB_STATES.includes(value);
}
