import { describe, expect, it } from "vitest";
import {
  MAX_JOB_INPUT_CHARS,
  hashJobInput,
  jobCreateInputSchema,
  jobIdInputSchema,
} from "./input";

const VALID = {
  tool: "resume_analyzer" as const,
  input: { text: "SYNTHETIC_RESUME_TEXT_001" },
  idempotencyKey: "synthetic_idem_key_001",
};

describe("public job input validation and request hash", () => {
  it("accepts strict bounded text input for allowlisted tools", () => {
    expect(jobCreateInputSchema.safeParse(VALID).success).toBe(true);
    const max = jobCreateInputSchema.safeParse({
      ...VALID,
      input: { text: "x".repeat(MAX_JOB_INPUT_CHARS) },
    });
    expect(max.success).toBe(true);
  });

  it("rejects unsupported tools, unknown fields, blank and oversize input", () => {
    expect(jobCreateInputSchema.safeParse({ ...VALID, tool: "other_tool" }).success).toBe(false);
    expect(
      jobCreateInputSchema.safeParse({
        ...VALID,
        input: { text: "SYNTHETIC_TEXT", extra: "SYNTHETIC_EXTRA" },
      }).success,
    ).toBe(false);
    expect(
      jobCreateInputSchema.safeParse({ ...VALID, extraTopLevel: "SYNTHETIC_EXTRA" }).success,
    ).toBe(false);
    expect(jobCreateInputSchema.safeParse({ ...VALID, input: { text: "" } }).success).toBe(false);
    expect(
      jobCreateInputSchema.safeParse({ ...VALID, input: { text: "   \n\t" } }).success,
    ).toBe(false);
    expect(
      jobCreateInputSchema.safeParse({
        ...VALID,
        input: { text: "x".repeat(MAX_JOB_INPUT_CHARS + 1) },
      }).success,
    ).toBe(false);
    expect(
      jobCreateInputSchema.safeParse({ ...VALID, idempotencyKey: "short" }).success,
    ).toBe(false);
    expect(
      jobCreateInputSchema.safeParse({ ...VALID, idempotencyKey: "bad key with spaces" }).success,
    ).toBe(false);
  });

  it("validates job IDs strictly", () => {
    expect(jobIdInputSchema.safeParse({ jobId: `job_${"a".repeat(20)}` }).success).toBe(true);
    for (const jobId of ["", "job_short", "../job_aaaaaaaaaaaaaaaaaaaa", "job_ " + "a".repeat(20)]) {
      expect(jobIdInputSchema.safeParse({ jobId }).success).toBe(false);
    }
    expect(jobIdInputSchema.safeParse({ jobId: `job_${"a".repeat(20)}`, extra: true }).success).toBe(
      false,
    );
  });

  it("hashes exact accepted input and tool deterministically", () => {
    const first = hashJobInput(VALID.tool, VALID.input);
    const second = hashJobInput(VALID.tool, { text: VALID.input.text });
    expect(first).toMatch(/^[0-9a-f]{64}$/);
    expect(second).toBe(first);
    expect(hashJobInput(VALID.tool, { text: `${VALID.input.text} ` })).not.toBe(first);
    expect(hashJobInput("jd_analyzer", VALID.input)).not.toBe(first);
  });
});
