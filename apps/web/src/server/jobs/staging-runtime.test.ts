import { describe, expect, it } from "vitest";
import { StagingUnavailableError } from "@/server/rate-limit/errors";
import { closeSharedStagingStore, getSharedStagingStore } from "./staging-runtime";

describe("shared staging Redis lifecycle", () => {
  it("fails closed without a Redis URL and reuses one store per URL", async () => {
    expect(() => getSharedStagingStore(null)).toThrow(StagingUnavailableError);
    expect(() => getSharedStagingStore("")).toThrow(StagingUnavailableError);
    await closeSharedStagingStore();
    try {
      const first = getSharedStagingStore("redis://127.0.0.1:6379/0");
      const same = getSharedStagingStore("redis://127.0.0.1:6379/0");
      expect(same).toBe(first);
      const changed = getSharedStagingStore("redis://127.0.0.1:6380/0");
      expect(changed).not.toBe(first);
      await closeSharedStagingStore();
      const fresh = getSharedStagingStore("redis://127.0.0.1:6380/0");
      expect(fresh).not.toBe(changed);
    } finally {
      await closeSharedStagingStore();
    }
  });
});
