// @vitest-environment node
import { describe, expect, it } from "vitest";
import { base64urlEncode, utf8 } from "../src/format";
import { handleMessage, type DeriveRequest } from "../src/kdf.worker";

const FAST = { memoryKiB: 1024, iterations: 2, parallelism: 1, hashLength: 32 };

function request(overrides: Partial<DeriveRequest> = {}): DeriveRequest {
  return {
    id: 1,
    type: "derive",
    passphrase: "SYNTHETIC_WORKER_PASS",
    salt: base64urlEncode(utf8("SYNTHETIC_SALT")),
    params: FAST,
    ...overrides,
  };
}

describe("worker protocol", () => {
  it("returns a 32-byte key on success", async () => {
    const reply = await handleMessage(request());
    expect(reply.id).toBe(1);
    expect(reply.ok).toBe(true);
    if (reply.ok) expect(Buffer.from(reply.key, "base64url")).toHaveLength(32);
  });

  it("returns codes only on derivation errors", async () => {
    const reply = await handleMessage(request({ params: { ...FAST, memoryKiB: 0 } }));
    expect(reply.ok).toBe(false);
    if (!reply.ok) {
      expect(reply.code).toBe("E_VAULT_KDF_FAILED");
      expect(JSON.stringify(reply)).not.toContain("SYNTHETIC_WORKER_PASS");
      expect(JSON.stringify(reply)).not.toContain("key");
    }
  });

  it("rejects malformed and unknown messages", async () => {
    for (const message of [null, 42, {}, { id: 2, type: "unknown" }, { id: "one", type: "derive" }]) {
      const reply = await handleMessage(message);
      expect(reply.ok).toBe(false);
      expect(reply.id).toBe(-1);
    }
  });

  it("rejects a malformed salt without echoing any value", async () => {
    const reply = await handleMessage(request({ salt: "bad*salt" }));
    expect(reply.ok).toBe(false);
    expect(JSON.stringify(reply)).not.toContain("bad*salt");
  });
});
