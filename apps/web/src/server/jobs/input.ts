/** Zod validation and deterministic request hashing for public job creation (T-025). */

import { createHash } from "node:crypto";
import { z } from "zod";
import {
  IDEMPOTENCY_PATTERN,
  JOB_ID_PATTERN,
  jobToolSchema,
  type JobTool,
} from "@/server/ai/contracts";

/** Matches the existing intake text bound (200,000 characters). */
export const MAX_JOB_INPUT_CHARS = 200_000;

const inputTextSchema = z
  .string()
  .min(1)
  .max(MAX_JOB_INPUT_CHARS)
  .refine((value) => value.trim().length > 0, {
    message: "Input must contain text.",
  });

/**
 * Stub-safe public input envelope. Only a bounded text field is accepted for
 * the deterministic stub; unknown fields are rejected rather than stripped so
 * caller content is never silently discarded.
 */
export const jobCreateInputSchema = z.strictObject({
  tool: jobToolSchema,
  input: z.strictObject({
    text: inputTextSchema,
  }),
  idempotencyKey: z.string().regex(IDEMPOTENCY_PATTERN),
});

export const jobIdInputSchema = z.strictObject({
  jobId: z.string().regex(JOB_ID_PATTERN),
});

export type JobCreateInput = z.infer<typeof jobCreateInputSchema>;
export type JobIdInput = z.infer<typeof jobIdInputSchema>;

function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalJson(item)).join(",")}]`;
  }
  if (value !== null && typeof value === "object") {
    const record = value as Record<string, unknown>;
    const keys = Object.keys(record).sort();
    return `{${keys
      .map((key) => `${JSON.stringify(key)}:${canonicalJson(record[key])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value);
}

/** SHA-256 of the exact accepted tool and input in canonical key order. */
export function hashJobInput(
  tool: JobTool,
  input: JobCreateInput["input"],
): string {
  const canonical = canonicalJson({
    input: { text: input.text },
    tool,
  });
  return createHash("sha256").update(canonical, "utf8").digest("hex");
}
