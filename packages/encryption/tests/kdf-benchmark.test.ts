// @vitest-environment node
import { writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { cpus } from "node:os";
import { describe, it } from "vitest";
import { DEFAULT_KDF_PARAMETERS, deriveKek } from "../src/kdf";
import { utf8 } from "../src/format";

describe("KDF timing observation", () => {
  it("measures five default-parameter derivations (not a pass/fail threshold)", async () => {
    const samples: number[] = [];
    for (let i = 0; i < 5; i++) {
      const started = performance.now();
      await deriveKek("SYNTHETIC_BENCHMARK_PASS", utf8(`SYNTHETIC_BENCHMARK_SALT_${i}`), DEFAULT_KDF_PARAMETERS);
      samples.push(performance.now() - started);
    }
    const ordered = [...samples].sort((a, b) => a - b);
    const min = ordered[0] ?? 0;
    const median = ordered[Math.floor(ordered.length / 2)] ?? 0;
    const max = ordered[ordered.length - 1] ?? 0;
    const cpu = cpus()[0]?.model ?? "unknown";
    const line =
      `KDF_BENCHMARK runs=${samples.length} memoryKiB=${DEFAULT_KDF_PARAMETERS.memoryKiB} ` +
      `iterations=${DEFAULT_KDF_PARAMETERS.iterations} parallelism=${DEFAULT_KDF_PARAMETERS.parallelism} ` +
      `minMs=${min.toFixed(1)} medianMs=${median.toFixed(1)} maxMs=${max.toFixed(1)} ` +
      `node=${process.version} cpu=${cpu} library=hash-wasm@4.13.0`;
    writeFileSync(join(tmpdir(), "applysmart-kdf-benchmark.txt"), line);
  });
});
