// @vitest-environment node
/** Informational 100-record bundle size/time measurement. No pass/fail gate. */
import { describe, expect, it } from "vitest";
import { createVault, deriveKek, encryptRecord, type DeriveFn } from "@applysmart/encryption";
import { createBundle, loadBundle } from "./bundle";

const FAST = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const derive: DeriveFn = async (phrase, salt) => await deriveKek(phrase, salt, FAST);
const PLAINTEXT = "SYNTHETIC_BUNDLE_PERFORMANCE_RECORD_TEXT";

function summarize(samples: number[]) {
  const sorted = [...samples].sort((a, b) => a - b);
  return {
    n: samples.length,
    minMs: Math.round(sorted[0]! * 100) / 100,
    medianMs: Math.round(sorted[1]! * 100) / 100,
    maxMs: Math.round(sorted[2]! * 100) / 100,
  };
}

describe("T-043 bundle performance (informational)", () => {
  it("measures export/validate for 100 synthetic records over three runs", async () => {
    const state = await createVault("SYNTHETIC_PERFORMANCE_PHRASE", derive);
    const records = [];
    for (let index = 0; index < 100; index += 1) {
      records.push(
        await encryptRecord(state.vaultKey, "resume", `${PLAINTEXT}_${index}`),
      );
    }

    const exportTimes: number[] = [];
    const importTimes: number[] = [];
    let bundleBytes = 0;
    for (let run = 0; run < 3; run += 1) {
      const startExport = performance.now();
      const bundle = await createBundle(state.header, records);
      const text = JSON.stringify(bundle);
      exportTimes.push(performance.now() - startExport);
      bundleBytes = new TextEncoder().encode(text).length;

      const startImport = performance.now();
      await loadBundle(text);
      importTimes.push(performance.now() - startImport);
    }

    const report = {
      records: records.length,
      seedPlaintextBytes: new TextEncoder().encode(PLAINTEXT).length * records.length,
      bundleBytes,
      export: summarize(exportTimes),
      importValidate: summarize(importTimes),
      environment: {
        node: process.version,
        vitest: "5.1.2",
        indexedDb: "not used (in-memory records)",
        kdf: "fast injected AsyncDeriveFn; default Node WebCrypto",
      },
      note: "Reference only; no threshold. Browser timing NOT RUN unless measured separately.",
    };
    process.stdout.write(`T043_BUNDLE_PERF ${JSON.stringify(report)}\n`);
    expect(bundleBytes).toBeGreaterThan(0);
  });
});
