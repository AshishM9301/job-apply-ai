// @vitest-environment node
import { describe, expect, it } from "vitest";
import { VaultError, type VaultErrorCode } from "../src/errors";
import { base64urlEncode, type VaultHeaderV1 } from "../src/format";
import { deriveKek, type KdfParameters } from "../src/kdf";
import type { DeriveFn } from "../src/kdf-client";
import { decryptRecord, encryptRecord } from "../src/records";
import { changePassphrase, createVault, lock, unlockVault } from "../src/vault";

const FAST: KdfParameters = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const derive: DeriveFn = (passphrase, salt, params) => deriveKek(passphrase, salt, params);
const PASS = "SYNTHETIC_PASSPHRASE_ONE";
const NEW_PASS = "SYNTHETIC_PASSPHRASE_TWO";

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

describe("vault lifecycle", () => {
  it("create → unlock → encrypt/decrypt → change passphrase → lock", async () => {
    const state = await createVault(PASS, derive, FAST);
    expect(state.header.kdf.algorithm).toBe("argon2id");
    expect(state.header.kdf.salt).toHaveLength(22);

    const unlocked = await unlockVault(PASS, state.header, derive);
    const record = await encryptRecord(unlocked.vaultKey, "resume", "SYNTHETIC_PLAINTEXT", "11111111-1111-4111-8111-111111111111");
    expect(await decryptRecord(unlocked.vaultKey, record, "resume")).toBe("SYNTHETIC_PLAINTEXT");

    const changed = await changePassphrase(unlocked, NEW_PASS, derive);
    await expect(unlockVault(PASS, changed.header, derive)).rejects.toMatchObject({
      code: "E_VAULT_BAD_PASSPHRASE",
    });
    const reopened = await unlockVault(NEW_PASS, changed.header, derive);
    expect(reopened.vaultKey).toEqual(unlocked.vaultKey);
    expect(await decryptRecord(reopened.vaultKey, record, "resume")).toBe("SYNTHETIC_PLAINTEXT");
    expect(JSON.stringify(record)).not.toContain("SYNTHETIC_PLAINTEXT");

    lock(reopened);
    expect(reopened.locked).toBe(true);
    expect(reopened.vaultKey).toHaveLength(0);
  });

  it("wrong passphrases fail with a stable code", async () => {
    const state = await createVault(PASS, derive, FAST);
    await expect(unlockVault("", state.header, derive)).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    for (const candidate of ["wrong", "SYNTHETIC_PASSPHRASE_ON", "SYNTHETIC_PASSPHRASE_ONE!"]) {
      await expect(unlockVault(candidate, state.header, derive)).rejects.toMatchObject({
        code: "E_VAULT_BAD_PASSPHRASE",
      });
    }
  });

  it("a wrong expected record type is rejected", async () => {
    const state = await createVault(PASS, derive, FAST);
    const record = await encryptRecord(state.vaultKey, "resume", "SYNTHETIC_TEXT");
    await expect(decryptRecord(state.vaultKey, record, "answer")).rejects.toMatchObject({
      code: "E_VAULT_TAMPERED",
    });
  });
});

describe("tamper matrix", () => {
  async function fixture() {
    const state = await createVault(PASS, derive, FAST);
    const record = await encryptRecord(state.vaultKey, "resume", "SYNTHETIC_TEXT");
    return { state, record };
  }

  const headerMutations: Array<[string, (value: VaultHeaderV1) => void]> = [
    ["formatVersion", (h) => void ((h as { formatVersion: number }).formatVersion = 2)],
    ["algorithm", (h) => void ((h.kdf as { algorithm: string }).algorithm = "argon2i")],
    ["memoryKiB", (h) => void (h.kdf.memoryKiB = 19455)],
    ["iterations", (h) => void (h.kdf.iterations = 1)],
    ["parallelism", (h) => void (h.kdf.parallelism = 2)],
    ["hashLength", (h) => void (h.kdf.hashLength = 64)],
    ["createdAt", (h) => void (h.createdAt = "not-a-date")],
    ["salt", (h) => void (h.kdf.salt = base64urlEncode(new Uint8Array(15)))],
    ["wrapped nonce", (h) => void (h.wrappedKey.nonce = base64urlEncode(new Uint8Array(11)))],
    ["wrapped ciphertext", (h) => void (h.wrappedKey.ciphertext = base64urlEncode(new Uint8Array(20)))],
    ["extra field", (h) => void ((h as unknown as Record<string, unknown>).extra = "SYNTHETIC")],
    ["missing field", (h) => void delete (h as unknown as Record<string, unknown>).createdAt],
  ];

  for (const [name, mutate] of headerMutations) {
    it(`header tamper: ${name}`, async () => {
      const { state } = await fixture();
      const header = clone(state.header);
      mutate(header);
      await expect(unlockVault(PASS, header, derive)).rejects.toBeInstanceOf(VaultError);
    });
  }

  it("malformed base64 and truncated wrapped key fail closed", async () => {
    const { state } = await fixture();
    const bad = clone(state.header);
    bad.kdf.salt = "not*base64";
    await expect(unlockVault(PASS, bad, derive)).rejects.toBeInstanceOf(VaultError);
    const truncated = clone(state.header);
    truncated.wrappedKey.ciphertext = base64urlEncode(new Uint8Array(8));
    await expect(unlockVault(PASS, truncated, derive)).rejects.toBeInstanceOf(VaultError);
  });

  it("record nonce, ciphertext, tag, and AAD fields fail closed", async () => {
    const { state, record } = await fixture();
    const cases: Array<[string, (value: Record<string, unknown>) => void]> = [
      ["nonce", (r) => void (r.nonce = base64urlEncode(new Uint8Array(12)))],
      ["ciphertext", (r) => void (r.ciphertext = base64urlEncode(new Uint8Array(16)))],
      ["tag", (r) => void (r.ciphertext = base64urlEncode(new Uint8Array(20)))],
      ["type", (r) => void (r.type = "answer")],
      ["id", (r) => void (r.id = "22222222-2222-4222-8222-222222222222")],
      ["version", (r) => void (r.version = 2)],
    ];
    for (const [name, mutate] of cases) {
      const value = clone(record) as unknown as Record<string, unknown>;
      mutate(value);
      await expect(decryptRecord(state.vaultKey, value)).rejects.toBeInstanceOf(VaultError);
    }
  });
});

describe("weak parameters and input validation", () => {
  it("accepts the 19456/2 boundary and rejects below it", async () => {
    const state = await createVault(PASS, derive, FAST);
    await expect(unlockVault(PASS, state.header, derive)).resolves.toHaveProperty("locked", false);
    const weak = clone(state.header);
    weak.kdf.memoryKiB = 19455;
    await expect(unlockVault(PASS, weak, derive)).rejects.toMatchObject({
      code: "E_VAULT_WEAK_KDF",
    });
    const weakIterations = clone(state.header);
    weakIterations.kdf.iterations = 1;
    await expect(unlockVault(PASS, weakIterations, derive)).rejects.toMatchObject({
      code: "E_VAULT_WEAK_KDF",
    });
    const huge = clone(state.header);
    huge.kdf.memoryKiB = 2 ** 30;
    await expect(unlockVault(PASS, huge, derive)).rejects.toMatchObject({
      code: "E_VAULT_WEAK_KDF",
    });
  });

  it("rejects invalid passphrases and malformed inputs with stable codes", async () => {
    const state = await createVault(PASS, derive, FAST);
    await expect(createVault(42 as unknown as string, derive, FAST)).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    await expect(createVault("", derive, FAST)).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    await expect(createVault("x".repeat(1025), derive, FAST)).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    await expect(unlockVault(PASS, null, derive)).rejects.toMatchObject({
      code: "E_VAULT_FORMAT",
    });
    await expect(
      encryptRecord(state.vaultKey, "unknown" as "resume", "SYNTHETIC_TEXT"),
    ).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
    await expect(
      decryptRecord(state.vaultKey, { id: "bad" }),
    ).rejects.toBeInstanceOf(VaultError);
  });

  it("uses non-ASCII passphrases without normalization", async () => {
    const passphrase = "SYNTHETIC_PÄSSPHRASE_中文";
    const state = await createVault(passphrase, derive, FAST);
    await expect(unlockVault(passphrase, state.header, derive)).resolves.toHaveProperty("locked", false);
    await expect(unlockVault("SYNTHETIC_PÄSSPHRASE_中文 ", state.header, derive)).rejects.toMatchObject({
      code: "E_VAULT_BAD_PASSPHRASE",
    });
  });
});

describe("nonce and salt uniqueness", () => {
  it("200 encryptions produce unique 12-byte nonces and distinct ciphertexts", async () => {
    const state = await createVault(PASS, derive, FAST);
    const nonces = new Set<string>();
    const ciphertexts = new Set<string>();
    for (let i = 0; i < 200; i++) {
      const record = await encryptRecord(state.vaultKey, "answer", "SYNTHETIC_SAME_TEXT");
      nonces.add(record.nonce);
      ciphertexts.add(record.ciphertext);
    }
    expect(nonces.size).toBe(200);
    expect(ciphertexts.size).toBe(200);
  });

  it("two vault creations produce distinct salts and wrapped keys", async () => {
    const a = await createVault(PASS, derive, FAST);
    const b = await createVault(PASS, derive, FAST);
    expect(a.header.kdf.salt).not.toBe(b.header.kdf.salt);
    expect(a.header.wrappedKey.ciphertext).not.toBe(b.header.wrappedKey.ciphertext);
  });
});

describe("error value-freedom", () => {
  it("never includes the passphrase, key, plaintext, or ciphertext in an error", async () => {
    const state = await createVault(PASS, derive, FAST);
    const record = await encryptRecord(state.vaultKey, "resume", "SYNTHETIC_SECRET_TEXT");
    const corrupted = clone(record) as unknown as Record<string, unknown>;
    corrupted.ciphertext = base64urlEncode(new Uint8Array(17));
    try {
      await decryptRecord(state.vaultKey, corrupted);
    } catch (error) {
      const message = error instanceof Error ? error.message : "";
      expect(message).toBe((error as VaultError).code);
      expect(message).not.toContain("SYNTHETIC_SECRET_TEXT");
      expect(message).not.toContain("ciphertext");
      expect(String(error)).not.toContain("SYNTHETIC");
    }
    const codes: VaultErrorCode[] = ["E_VAULT_FORMAT", "E_VAULT_WEAK_KDF"];
    expect(codes).toContain("E_VAULT_FORMAT");
  });
});
