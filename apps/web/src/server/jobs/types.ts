/** Server-only public views and the narrow control-plane client seam (T-025). */

import type { RequestContextOptions } from "@/server/ai/client";
import type {
  JobCreated,
  JobResult,
  JobStatus,
  JobSubmitRequest,
} from "@/server/ai/contracts";

export const PUBLIC_JOB_STATES = [
  "queued",
  "running",
  "succeeded",
  "failed",
  "cancelled",
  "expired",
] as const;
export type PublicJobStatusValue = (typeof PUBLIC_JOB_STATES)[number];

export const PUBLIC_JOB_TOOLS = [
  "resume_analyzer",
  "jd_analyzer",
  "gap_finder",
  "questionnaire",
  "resume_creator",
  "cover_letter",
] as const;
export type PublicJobTool = (typeof PUBLIC_JOB_TOOLS)[number];

export interface PublicJobError {
  code: string;
  message: string;
}

export interface PublicJobStatus {
  schemaVersion: "1.0.0";
  jobId: string;
  tool: PublicJobTool;
  /** Public wire name for the internal `state` field (ARCHITECTURE §5.2/§6.4). */
  status: PublicJobStatusValue;
  progress: number;
  phase: string | null;
  createdAt: string;
  updatedAt: string;
  expiresAt: string | null;
  warnings: string[];
  error: PublicJobError | null;
}

export interface PublicJobCreated {
  jobId: string;
  status: PublicJobStatusValue;
  expiresAt: string | null;
}

export interface PublicJobUsage {
  inputTokens: number;
  outputTokens: number;
  llmCalls: number;
  retries: number;
  durationMs: number;
}

export interface PublicJobResult {
  schemaVersion: "1.0.0";
  jobId: string;
  tool: PublicJobTool;
  result: Record<string, unknown>;
  warnings: string[];
  usage: PublicJobUsage;
}

/** Structural subset of InternalAiClient used by the job service. */
export interface JobControlClient {
  submitJob(
    input: JobSubmitRequest,
    options?: RequestContextOptions,
  ): Promise<JobCreated>;
  getJobStatus(
    binding: string,
    jobId: string,
    options?: RequestContextOptions,
  ): Promise<JobStatus>;
  getJobResult(
    binding: string,
    jobId: string,
    options?: RequestContextOptions,
  ): Promise<JobResult>;
  cancelJob(
    binding: string,
    jobId: string,
    options?: RequestContextOptions,
  ): Promise<JobStatus>;
}
