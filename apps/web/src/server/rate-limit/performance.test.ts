/** Informational limiter cost; no pass/fail threshold. */
import { describe, expect, it } from "vitest";
import type { Clock } from "@/server/session/types";
import {
  ATOMIC_CONSUME_LUA,
  MemoryRateLimitStore,
  RedisRateLimitStore,
  type LimitRule,
  type RedisEvalClient,
} from "./limiter";

const clock: Clock = { now: () => 1_700_000_000 };
const bucket = "e".repeat(64);
const rule: LimitRule = {
  scope: "ip-request",
  bucket,
  limit: 100_000,
  windowStart: clock.now(),
  windowEnd: clock.now() + 3600,
};

class CountingEvalClient implements RedisEvalClient {
  calls = 0;
  async eval(script: string): Promise<unknown> {
    if (script !== ATOMIC_CONSUME_LUA) throw new Error("unexpected script");
    this.calls += 1;
    return [1];
  }
}

function stats(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b);
  return {
    n: values.length,
    minMs: Math.round(sorted[0]! * 100) / 100,
    medianMs: Math.round(sorted[1]! * 100) / 100,
    maxMs: Math.round(sorted[2]! * 100) / 100,
  };
}

describe("T-010 limiter performance (informational)", () => {
  it("measures 1000 memory and injected-EVAL consumes over three runs", async () => {
    const operations = 1000;
    const memory: number[] = [];
    const evalPath: number[] = [];
    for (let run = 0; run < 3; run += 1) {
      const memoryStore = new MemoryRateLimitStore(clock);
      const redisStore = new RedisRateLimitStore(async () => new CountingEvalClient(), clock);
      const startMemory = performance.now();
      for (let index = 0; index < operations; index += 1) {
        await memoryStore.consume([rule]);
      }
      memory.push(performance.now() - startMemory);

      const startEval = performance.now();
      for (let index = 0; index < operations; index += 1) {
        await redisStore.consume([rule]);
      }
      evalPath.push(performance.now() - startEval);
    }
    const report = {
      operations,
      memory: stats(memory),
      injectedEval: stats(evalPath),
      note: "Reference only; no threshold. Fake client, no live Redis. Lua is O(rules) per call.",
      environment: { node: process.version },
    };
    process.stdout.write(`T010_LIMITER_PERF ${JSON.stringify(report)}\n`);
    expect(operations).toBeGreaterThan(0);
  });
});
