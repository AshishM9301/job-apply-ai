import { describe, expect, it, vi } from "vitest";

vi.mock("@/server/config/env", () => ({
  getServerEnv: () => {
    throw new Error("ENV_ACCESSED_AT_IMPORT");
  },
  REDACTED: "[REDACTED]",
}));

describe("signer module import", () => {
  it("performs no I/O and reads no secret at module scope", async () => {
    const imported = await import("./signer");
    expect(typeof imported.createInternalHeaders).toBe("function");
    expect(typeof imported.getInternalSigningSecret).toBe("function");
  });
});
