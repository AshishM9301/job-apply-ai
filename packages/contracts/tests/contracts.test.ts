import { describe, expect, expectTypeOf, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  ClaimLedgerSchema,
  ClaimSchema,
  ErrorResponseSchema,
  EvidenceItemSchema,
  JobCreatedSchema,
  JobDescriptionSchema,
  JobStatusSchema,
  ResumeProfileSchema,
} from "../src/index";
import type { ClaimLedger } from "../src/index";

const schemas = {
  ErrorResponse: ErrorResponseSchema,
  JobCreated: JobCreatedSchema,
  JobStatus: JobStatusSchema,
  EvidenceItem: EvidenceItemSchema,
  Claim: ClaimSchema,
  ClaimLedger: ClaimLedgerSchema,
  ResumeProfile: ResumeProfileSchema,
  JobDescription: JobDescriptionSchema,
};

type ModelName = keyof typeof schemas;

const fixturesDir = join(
  dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "..",
  "services",
  "ai",
  "tests",
  "fixtures",
  "contracts",
);

function readFixtures(kind: "valid" | "invalid"): Array<{ name: string; model: ModelName; data: unknown }> {
  const directory = join(fixturesDir, kind);
  return readdirSync(directory)
    .filter((name) => name.endsWith(".json"))
    .sort()
    .map((name) => {
      const model = name.split(".")[0] as ModelName;
      const data: unknown = JSON.parse(readFileSync(join(directory, name), "utf8"));
      return { name, model, data };
    });
}

describe("contract fixtures", () => {
  it("has a schema for every fixture model", () => {
    for (const fixture of [...readFixtures("valid"), ...readFixtures("invalid")]) {
      expect(schemas[fixture.model], fixture.name).toBeDefined();
    }
  });

  it("accepts every valid fixture", () => {
    for (const fixture of readFixtures("valid")) {
      const result = schemas[fixture.model].safeParse(fixture.data);
      expect(result.success, fixture.name).toBe(true);
    }
  });

  it("rejects every invalid fixture", () => {
    for (const fixture of readFixtures("invalid")) {
      const result = schemas[fixture.model].safeParse(fixture.data);
      expect(result.success, fixture.name).toBe(false);
    }
  });
});

describe("evidence and claim contracts", () => {
  it("infers a usable ClaimLedger type", () => {
    const ledger: ClaimLedger = ClaimLedgerSchema.parse({
      schemaVersion: "1.0.0",
      claims: [],
      evidence: [],
      warnings: [],
    });
    expectTypeOf(ledger.schemaVersion).toEqualTypeOf<"1.0.0">();
    expect(ledger.claims).toEqual([]);
  });
});

describe("schemaVersion on top-level envelopes", () => {
  it("is present in every generated Zod object shape", () => {
    expect(ErrorResponseSchema.shape).toHaveProperty("schemaVersion");
    expect(JobCreatedSchema.shape).toHaveProperty("schemaVersion");
    expect(JobStatusSchema.shape).toHaveProperty("schemaVersion");
  });

  it("is present in the exported TypeScript types", () => {
    expectTypeOf(ErrorResponseSchema.shape).toHaveProperty("schemaVersion");
    expectTypeOf(JobCreatedSchema.shape).toHaveProperty("schemaVersion");
    expectTypeOf(JobStatusSchema.shape).toHaveProperty("schemaVersion");
  });

  it("defaults to 1.0.0 when omitted from a valid ErrorResponse fixture", () => {
    const fixture = readFixtures("valid").find((entry) => entry.model === "ErrorResponse");
    expect(fixture, "ErrorResponse fixture").toBeDefined();
    const parsed = ErrorResponseSchema.parse(fixture?.data);
    expect(parsed.schemaVersion).toBe("1.0.0");
  });
});
