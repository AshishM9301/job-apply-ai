/** Internal-to-public job view mapping and fixed-value sanitization (T-025). */

import { InternalAiError } from "@/server/ai/client";
import { jobToolSchema, type JobResult, type JobStatus } from "@/server/ai/contracts";
import { sanitizeJobError } from "./errors";
import type {
  PublicJobResult,
  PublicJobStatus,
  PublicJobStatusValue,
  PublicJobTool,
} from "./types";
import { PUBLIC_JOB_STATES } from "./types";

function unavailable(): never {
  throw new InternalAiError("E_UNAVAILABLE", 503);
}

function publicTool(value: string): PublicJobTool {
  const parsed = jobToolSchema.safeParse(value);
  if (!parsed.success) unavailable();
  return parsed.data;
}

function publicStatusValue(value: string): PublicJobStatusValue {
  if (!(PUBLIC_JOB_STATES as readonly string[]).includes(value)) unavailable();
  return value as PublicJobStatusValue;
}

export function toPublicJobStatus(
  status: JobStatus,
  expectedJobId: string,
): PublicJobStatus {
  if (status.jobId !== expectedJobId) unavailable();
  return {
    schemaVersion: "1.0.0",
    jobId: status.jobId,
    tool: publicTool(status.tool),
    status: publicStatusValue(status.state),
    progress: status.progress,
    phase: status.phase ?? null,
    createdAt: status.createdAt,
    updatedAt: status.updatedAt,
    expiresAt: status.expiresAt ?? null,
    warnings: [...(status.warnings ?? [])],
    error: sanitizeJobError(status.error),
  };
}

export function toPublicJobResult(
  result: JobResult,
  expectedJobId: string,
): PublicJobResult {
  if (result.jobId !== expectedJobId) unavailable();
  const usage = result.usage ?? {
    inputTokens: 0,
    outputTokens: 0,
    llmCalls: 0,
    retries: 0,
    durationMs: 0,
  };
  return {
    schemaVersion: "1.0.0",
    jobId: result.jobId,
    tool: publicTool(result.tool),
    result: result.result === undefined ? {} : { ...result.result },
    warnings: [...(result.warnings ?? [])],
    usage: {
      inputTokens: usage.inputTokens,
      outputTokens: usage.outputTokens,
      llmCalls: usage.llmCalls,
      retries: usage.retries,
      durationMs: usage.durationMs,
    },
  };
}
