// @vitest-environment node
import { describe, expect, it } from "vitest";
import { validateHeader, type KdfParams } from "../src/format";
import { DEFAULT_KDF_PARAMETERS, type KdfParameters } from "../src/kdf";
import type { DeriveFn } from "../src/kdf-client";
import { decryptRecord, encryptRecord } from "../src/records";
import { createVault, unlockVault } from "../src/vault";

const FAST: KdfParameters = {
  memoryKiB: 19456,
  iterations: 2,
  parallelism: 1,
  hashLength: 32,
};

type Rejected = [string, unknown, "E_VAULT_WEAK_KDF" | "E_VAULT_FORMAT"];

const rejected: Rejected[] = [
  ["sub-minimum memory", { ...FAST, memoryKiB: 19455 }, "E_VAULT_WEAK_KDF"],
  ["one iteration", { ...FAST, iterations: 1 }, "E_VAULT_WEAK_KDF"],
  ["parallelism two", { ...FAST, parallelism: 2 }, "E_VAULT_WEAK_KDF"],
  ["hash length 64", { ...FAST, hashLength: 64 }, "E_VAULT_WEAK_KDF"],
  ["non-integer memory", { ...FAST, memoryKiB: 19456.5 }, "E_VAULT_FORMAT"],
  ["negative memory", { ...FAST, memoryKiB: -1 }, "E_VAULT_WEAK_KDF"],
  ["NaN memory", { ...FAST, memoryKiB: Number.NaN }, "E_VAULT_FORMAT"],
  ["Infinity memory", { ...FAST, memoryKiB: Number.POSITIVE_INFINITY }, "E_VAULT_FORMAT"],
  ["too many iterations", { ...FAST, iterations: 101 }, "E_VAULT_WEAK_KDF"],
  ["over maximum memory", { ...FAST, memoryKiB: 1048577 }, "E_VAULT_WEAK_KDF"],
  ["missing field", { memoryKiB: FAST.memoryKiB }, "E_VAULT_FORMAT"],
  ["extra field", { ...FAST, extra: "SYNTHETIC" }, "E_VAULT_FORMAT"],
  ["caller-supplied algorithm", { ...FAST, algorithm: "argon2i" }, "E_VAULT_FORMAT"],
  ["null", null, "E_VAULT_FORMAT"],
  ["non-object", "SYNTHETIC", "E_VAULT_FORMAT"],
];

describe("createVault parameter validation", () => {
  for (const [name, value, code] of rejected) {
    it(`rejects ${name} before derivation`, async () => {
      let calls = 0;
      const derive: DeriveFn = async () => {
        calls++;
        throw new Error("derive must not be called");
      };
      await expect(
        createVault("SYNTHETIC_PASS", derive, value as KdfParameters),
      ).rejects.toMatchObject({ code });
      expect(calls).toBe(0);
    });
  }

  it("accepts the minimum boundary and decrypts records", async () => {
    const state = await createVault("SYNTHETIC_PASS", async (passphrase, salt, params) => {
      const { deriveKek } = await import("../src/kdf");
      return await deriveKek(passphrase, salt, params);
    }, FAST);
    expect(() => validateHeader(state.header)).not.toThrow();
    const record = await encryptRecord(state.vaultKey, "resume", "SYNTHETIC_TEXT");
    expect(await decryptRecord(state.vaultKey, record, "resume")).toBe("SYNTHETIC_TEXT");
  });

  it("accepts the documented default parameters", async () => {
    const state = await createVault("SYNTHETIC_PASS", async (passphrase, salt, params) => {
      const { deriveKek } = await import("../src/kdf");
      return await deriveKek(passphrase, salt, params);
    }, DEFAULT_KDF_PARAMETERS);
    const reopened = await unlockVault("SYNTHETIC_PASS", state.header, async (passphrase, salt, params) => {
      const { deriveKek } = await import("../src/kdf");
      return await deriveKek(passphrase, salt, params);
    });
    expect(reopened.vaultKey).toEqual(state.vaultKey);
  });

  it("a header mutated below the minimum still fails as before", async () => {
    const state = await createVault("SYNTHETIC_PASS", async (passphrase, salt, params) => {
      const { deriveKek } = await import("../src/kdf");
      return await deriveKek(passphrase, salt, params);
    }, FAST);
    const header = JSON.parse(JSON.stringify(state.header)) as VaultHeaderPayload;
    header.kdf.memoryKiB = 19455;
    expect(() => validateHeader(header)).toThrow();
  });
});

interface VaultHeaderPayload {
  kdf: KdfParams;
  [key: string]: unknown;
}
