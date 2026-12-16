import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { basename, join } from "node:path";
import { tmpdir } from "node:os";
import { createRequire } from "node:module";
import { createVault, deriveKek, type VaultState } from "@applysmart/encryption";
import { createVaultAdapter } from "./adapter";
import { VAULT_DB_NAME } from "./schema";

const FAST = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const COUNT = 100;
const cwd = process.cwd();
const webRoot = basename(cwd) === "web" ? cwd : join(cwd, "apps", "web");
const requireFromWeb = createRequire(join(webRoot, "package.json"));

function packageVersion(name: string): string {
  try {
    return JSON.parse(readFileSync(requireFromWeb.resolve(`${name}/package.json`), "utf8")).version;
  } catch {
    const direct = join(webRoot, "node_modules", name, "package.json");
    try {
      return JSON.parse(readFileSync(direct, "utf8")).version;
    } catch {
      return "unresolved";
    }
  }
}

function summarize(samples: number[]) {
  const sorted = [...samples].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  const median =
    sorted.length % 2 === 0 ? (sorted[mid - 1]! + sorted[mid]!) / 2 : sorted[mid]!;
  const mean = samples.reduce((sum, value) => sum + value, 0) / samples.length;
  const round = (value: number) => Math.round(value * 100) / 100;
  return {
    medianMs: round(median),
    meanMs: round(mean),
    minMs: round(sorted[0]!),
    maxMs: round(sorted[sorted.length - 1]!),
  };
}

async function makeState(): Promise<VaultState> {
  return await createVault(
    "SYNTHETIC_PERF_PHRASE",
    async (phrase, salt, params) => await deriveKek(phrase, salt, params),
    FAST,
  );
}

describe("vault storage performance (informational, fake-indexeddb)", () => {
  it("measures writing and reading/listing 100 synthetic records", async () => {
    const name = `${VAULT_DB_NAME}-perf-${crypto.randomUUID()}`;
    const adapter = createVaultAdapter(name);
    const state = await makeState();

    const ids: string[] = [];
    const writes: number[] = [];
    const writeStart = performance.now();
    for (let i = 0; i < COUNT; i += 1) {
      const start = performance.now();
      const record = await adapter.putRecord(state, "resume", `SYNTHETIC_PERF_RECORD_${i}`);
      writes.push(performance.now() - start);
      ids.push(record.id);
    }
    const totalWriteMs = performance.now() - writeStart;

    const reads: number[] = [];
    const readStart = performance.now();
    for (const id of ids) {
      const start = performance.now();
      expect(await adapter.getRecord(state, id)).toContain("SYNTHETIC_PERF_RECORD_");
      reads.push(performance.now() - start);
    }
    const totalReadMs = performance.now() - readStart;

    const listStart = performance.now();
    const listed = await adapter.listRecords();
    const listMs = performance.now() - listStart;
    expect(listed).toHaveLength(COUNT);

    const report = {
      count: COUNT,
      write: { ...summarize(writes), totalMs: Math.round(totalWriteMs * 100) / 100 },
      read: { ...summarize(reads), totalMs: Math.round(totalReadMs * 100) / 100 },
      listMs: Math.round(listMs * 100) / 100,
      environment: {
        node: process.version,
        vitest: packageVersion("vitest"),
        jsdom: packageVersion("jsdom"),
        fakeIndexedDb: packageVersion("fake-indexeddb"),
        indexedDb: "fake-indexeddb/auto (in-memory, Node WebCrypto)",
      },
      note: "Informational only. Browser IndexedDB timing NOT RUN (T-042/T-017). No pass/fail threshold; parameters unchanged.",
    };
    const output = join(tmpdir(), "t041-perf-results.json");
    writeFileSync(output, `${JSON.stringify(report, null, 2)}\n`);
    process.stdout.write(`T041_PERF ${JSON.stringify(report)}\n`);
    expect(existsSync(output)).toBe(true);
    await adapter.deleteVault();
  });
});
