/** Local strict validation for the private internal AI job contracts (T-024). */
import { z } from "zod";

export const JOB_TOOL_VALUES = [
  "resume_analyzer",
  "jd_analyzer",
  "gap_finder",
  "questionnaire",
  "resume_creator",
  "cover_letter",
] as const;
export const JOB_STATE_VALUES = [
  "queued",
  "running",
  "succeeded",
  "failed",
  "cancelled",
  "expired",
] as const;

export const HEX64_PATTERN = /^[0-9a-f]{64}$/;
export const HANDLE_PATTERN = /^hdl_[0-9a-f]{64}$/;
export const JOB_ID_PATTERN = /^job_[A-Za-z0-9_-]{16,54}$/;
export const IDEMPOTENCY_PATTERN = /^[A-Za-z0-9_-]{8,128}$/;
export const REQUEST_ID_PATTERN = /^[A-Za-z0-9_-]{8,64}$/;

export const jobToolSchema = z.enum(JOB_TOOL_VALUES);
export const jobStateSchema = z.enum(JOB_STATE_VALUES);

export const jobSubmitRequestSchema = z.strictObject({
  schemaVersion: z.literal("1.0.0").default("1.0.0"),
  handle: z.string().regex(HANDLE_PATTERN),
  sessionBinding: z.string().regex(HEX64_PATTERN),
  idempotencyKey: z.string().regex(IDEMPOTENCY_PATTERN),
  digest: z.string().regex(HEX64_PATTERN),
  tool: jobToolSchema,
});

export const jobLookupRequestSchema = z.strictObject({
  schemaVersion: z.literal("1.0.0").default("1.0.0"),
  jobId: z.string().regex(JOB_ID_PATTERN),
  sessionBinding: z.string().regex(HEX64_PATTERN),
});

export const jobCancelRequestSchema = jobLookupRequestSchema;

export const jobPurgeRequestSchema = z.strictObject({
  schemaVersion: z.literal("1.0.0").default("1.0.0"),
  sessionBinding: z.string().regex(HEX64_PATTERN),
});

const errorBodySchema = z.object({
  code: z.string().regex(/^E_[A-Z_]+$/),
  message: z.string(),
  requestId: z.string().nullable().optional(),
  fields: z.array(z.string()).nullable().optional(),
});

export const jobCreatedSchema = z.object({
  schemaVersion: z.literal("1.0.0"),
  jobId: z.string().min(1),
  state: jobStateSchema,
  createdAt: z.string(),
});

export const jobStatusSchema = z.object({
  schemaVersion: z.literal("1.0.0"),
  jobId: z.string().min(1),
  tool: z.string().min(1),
  state: jobStateSchema,
  progress: z.number().int().min(0).max(100),
  phase: z.string().nullable().optional(),
  createdAt: z.string(),
  updatedAt: z.string(),
  expiresAt: z.string().nullable().optional(),
  error: errorBodySchema.nullable().optional(),
  warnings: z.array(z.string()).optional(),
});

const usageSchema = z.object({
  inputTokens: z.number().int().nonnegative(),
  outputTokens: z.number().int().nonnegative(),
  llmCalls: z.number().int().nonnegative(),
  retries: z.number().int().nonnegative(),
  durationMs: z.number().int().nonnegative(),
});

export const jobResultSchema = z.object({
  schemaVersion: z.literal("1.0.0"),
  jobId: z.string().min(1),
  tool: jobToolSchema,
  result: z.record(z.string(), z.unknown()).optional(),
  warnings: z.array(z.string()).optional(),
  usage: usageSchema.optional(),
});

export const jobPurgeResponseSchema = z.object({
  schemaVersion: z.literal("1.0.0"),
  status: z.enum(["deleted", "partial"]),
  retryAfter: z.number().int().positive().nullable().optional(),
});

export const errorResponseSchema = z.object({
  schemaVersion: z.literal("1.0.0").optional(),
  error: z.object({
    code: z.string().regex(/^E_[A-Z_]+$/),
    message: z.string().optional(),
    requestId: z.string().nullable().optional(),
    fields: z.array(z.string()).nullable().optional(),
  }),
});

export type JobTool = (typeof JOB_TOOL_VALUES)[number];
export type JobState = (typeof JOB_STATE_VALUES)[number];
export type JobSubmitRequest = z.infer<typeof jobSubmitRequestSchema>;
export type JobCancelRequest = z.infer<typeof jobCancelRequestSchema>;
export type JobPurgeRequest = z.infer<typeof jobPurgeRequestSchema>;
export type JobCreated = z.infer<typeof jobCreatedSchema>;
export type JobStatus = z.infer<typeof jobStatusSchema>;
export type JobResult = z.infer<typeof jobResultSchema>;
export type JobPurgeResponse = z.infer<typeof jobPurgeResponseSchema>;
