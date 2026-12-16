// @vitest-environment node
/** Informational, reproducible real-KDF measurement. No pass/fail threshold. */
import { describe, expect, it } from "vitest";
import { DEFAULT_KDF_PARAMETERS, deriveKek } from "@applysmart/encryption";

describe("T-042 KDF timing (informational)", () => {
  it("measures three default-parameter Argon2id derivations", async () => {
    const samples: number[] = [];
    for (let run = 0; run < 3; run += 1) {
      const salt = crypto.getRandomValues(new Uint8Array(16));
      const start = performance.now();
      await deriveKek("SYNTHETIC_TIMING_PHRASE", salt, DEFAULT_KDF_PARAMETERS);
      samples.push(Math.round((performance.now() - start) * 100) / 100);
    }
    const sorted = [...samples].sort((a, b) => a - b);
    const report = {
      n: samples.length,
      parameters: DEFAULT_KDF_PARAMETERS,
      minMs: sorted[0]!,
      medianMs: sorted[1]!,
      maxMs: sorted[2]!,
      samplesMs: samples,
      environment: {
        node: process.version,
        implementation: "hash-wasm local WASM Argon2id",
        context: "Node host, not browser Worker",
      },
      note: "Reference only; browser/Worker timing is separate. No threshold is created.",
    };
    process.stdout.write(`T042_KDF_TIMING ${JSON.stringify(report)}\n`);
    expect(samples.every((value) => value > 0)).toBe(true);
  });
});
