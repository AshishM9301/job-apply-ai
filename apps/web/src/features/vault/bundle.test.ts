// @vitest-environment node
/** Bundle format, canonical checksum, and untrusted-input rejection. */
import { describe, expect, it } from "vitest";
import {
  VaultError,
  createVault,
  encryptRecord,
  type VaultHeaderV1,
  type VaultRecordV1,
} from "@applysmart/encryption";
import {
  BUNDLE_VERSION,
  MAX_BUNDLE_BYTES,
  MAX_RECORDS,
  canonicalBundleText,
  createBundle,
  loadBundle,
  type BundleBody,
  type VaultBundleV1,
} from "./bundle";

const FAST = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const PHRASE = "SYNTHETIC_PHRASE_A";
const derive = async (phrase: string, salt: Uint8Array) =>
  (await import("@applysmart/encryption")).deriveKek(phrase, salt, FAST);

async function seed() {
  const state = await createVault(PHRASE, derive);
  const records = [
    await encryptRecord(state.vaultKey, "profile", "SYNTHETIC_SENTINEL_ONE"),
    await encryptRecord(state.vaultKey, "resume", "SYNTHETIC_SENTINEL_TWO"),
  ];
  return { state, records };
}

function bodyOf(bundle: VaultBundleV1): BundleBody {
  return {
    bundleVersion: bundle.bundleVersion,
    exportedAt: bundle.exportedAt,
    vault: bundle.vault,
  };
}

function bytesToBase64url(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function rechecksum(body: BundleBody): Promise<string> {
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(canonicalBundleText(body)),
  );
  return bytesToBase64url(new Uint8Array(digest));
}

function withChecksum(body: BundleBody, digest: string): VaultBundleV1 {
  return { ...body, checksum: { algorithm: "SHA-256", digest } };
}

describe("encrypted vault bundle", () => {
  it("produces a versioned bundle whose checksum is canonical and contains no plaintext", async () => {
    const { state, records } = await seed();
    const bundle = await createBundle(state.header, records, "2026-01-01T00:00:00.000Z");
    expect(bundle.bundleVersion).toBe(BUNDLE_VERSION);
    expect(bundle.checksum.algorithm).toBe("SHA-256");
    expect(bundle.checksum.digest).toMatch(/^[A-Za-z0-9_-]{43}$/);

    const text = JSON.stringify(bundle);
    expect(text).not.toContain("SYNTHETIC_SENTINEL_ONE");
    expect(text).not.toContain("SYNTHETIC_SENTINEL_TWO");
    expect(text).not.toContain(PHRASE);

    // Different top-level key insertion order yields the identical canonical form.
    const body = bodyOf(bundle);
    const reordered = {
      vault: body.vault,
      bundleVersion: body.bundleVersion,
      exportedAt: body.exportedAt,
    };
    expect(canonicalBundleText(reordered)).toBe(canonicalBundleText(body));
    expect(await loadBundle(text)).toEqual(bundle);
  });

  it("rejects non-JSON, wrong version, missing fields, and oversized input", async () => {
    await expect(loadBundle("not json")).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
    await expect(loadBundle("{}")).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
    await expect(loadBundle("x".repeat(MAX_BUNDLE_BYTES + 1))).rejects.toMatchObject({
      code: "E_VAULT_FORMAT",
    });
    const { state, records } = await seed();
    const bundle = await createBundle(state.header, records);
    await expect(
      loadBundle(JSON.stringify({ ...bundle, bundleVersion: 2 })),
    ).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
  });

  it("rejects checksum mismatch and tampered ciphertext", async () => {
    const { state, records } = await seed();
    const bundle = await createBundle(state.header, records);
    const tampered: VaultBundleV1 = {
      ...bundle,
      vault: {
        ...bundle.vault,
        records: [
          {
            ...records[0]!,
            ciphertext: records[0]!.ciphertext.slice(0, -1) +
              (records[0]!.ciphertext.endsWith("A") ? "B" : "A"),
          },
          records[1]!,
        ],
      },
    };
    await expect(loadBundle(JSON.stringify(tampered))).rejects.toMatchObject({
      code: "E_VAULT_FORMAT",
    });
  });

  it("rejects duplicate ids, too many records, weak KDF, and version mismatch after checksum repair", async () => {
    const { state, records } = await seed();
    const base = bodyOf(await createBundle(state.header, records));

    const duplicate: BundleBody = {
      ...base,
      vault: { ...base.vault, records: [records[0]!, { ...records[1]!, id: records[0]!.id }] },
    };
    await expect(
      loadBundle(JSON.stringify(withChecksum(duplicate, await rechecksum(duplicate)))),
    ).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });

    const many: VaultRecordV1[] = Array.from({ length: MAX_RECORDS + 1 }, (_, index) => ({
      ...records[0]!,
      id: crypto.randomUUID(),
      createdAt: new Date(Date.UTC(2020, 0, 1, 0, 0, index % 60)).toISOString(),
    }));
    const tooMany: BundleBody = { ...base, vault: { ...base.vault, records: many } };
    await expect(
      loadBundle(JSON.stringify(withChecksum(tooMany, await rechecksum(tooMany)))),
    ).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });

    const weakHeader = {
      ...state.header,
      kdf: { ...state.header.kdf, memoryKiB: 19455 },
    } as VaultHeaderV1;
    const weak: BundleBody = { ...base, vault: { ...base.vault, header: weakHeader } };
    await expect(
      loadBundle(JSON.stringify(withChecksum(weak, await rechecksum(weak)))),
    ).rejects.toMatchObject({ code: "E_VAULT_WEAK_KDF" });

    const wrongVersion: BundleBody = {
      ...base,
      vault: {
        ...base.vault,
        records: [{ ...records[0]!, version: 2 }] as unknown as VaultRecordV1[],
      },
    };
    await expect(
      loadBundle(JSON.stringify(withChecksum(wrongVersion, await rechecksum(wrongVersion)))),
    ).rejects.toBeInstanceOf(VaultError);
  });

  it("rejects a checksum with a wrong algorithm label", async () => {
    const { state, records } = await seed();
    const bundle = await createBundle(state.header, records);
    const bad = {
      ...bundle,
      checksum: { algorithm: "SHA-1", digest: bundle.checksum.digest },
    };
    await expect(loadBundle(JSON.stringify(bad))).rejects.toMatchObject({
      code: "E_VAULT_FORMAT",
    });
  });
});
