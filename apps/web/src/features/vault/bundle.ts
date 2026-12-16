/** Versioned encrypted vault bundle (client-only). The bundle contains only the
 * validated header, the stored encrypted envelopes, and a public checksum; no
 * plaintext, passphrase, or key material is ever written into it. */

import {
  VaultError,
  validateHeader,
  validateRecord,
  type VaultHeaderV1,
  type VaultRecordV1,
} from "@applysmart/encryption";

export const BUNDLE_VERSION = 1;
export const MAX_BUNDLE_BYTES = 5 * 1024 * 1024;
export const MAX_RECORDS = 1000;
export const BUNDLE_FILENAME = "applysmart-vault-v1.json";

export interface VaultBundleV1 {
  bundleVersion: 1;
  exportedAt: string;
  vault: { header: VaultHeaderV1; records: VaultRecordV1[] };
  checksum: { algorithm: "SHA-256"; digest: string };
}

export type BundleBody = Omit<VaultBundleV1, "checksum">;

/** Canonical form: recursively sorted object keys, arrays in order, no whitespace. */
function stable(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(stable);
  if (value !== null && typeof value === "object") {
    const sorted: Record<string, unknown> = {};
    for (const key of Object.keys(value as Record<string, unknown>).sort()) {
      sorted[key] = stable((value as Record<string, unknown>)[key]);
    }
    return sorted;
  }
  return value;
}

export function canonicalBundleText(body: BundleBody): string {
  return JSON.stringify(stable(body));
}

function bytesToBase64url(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function checksumOf(body: BundleBody): Promise<string> {
  const bytes = new TextEncoder().encode(canonicalBundleText(body));
  return bytesToBase64url(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)));
}

export async function createBundle(
  header: VaultHeaderV1,
  records: VaultRecordV1[],
  exportedAt: string = new Date().toISOString(),
): Promise<VaultBundleV1> {
  const checkedHeader = validateHeader(header);
  const checkedRecords = records.map((record) => validateRecord(record));
  if (checkedRecords.length > MAX_RECORDS) throw new VaultError("E_VAULT_FORMAT");
  if (new Set(checkedRecords.map((record) => record.id)).size !== checkedRecords.length) {
    throw new VaultError("E_VAULT_FORMAT");
  }
  const body: BundleBody = {
    bundleVersion: BUNDLE_VERSION,
    exportedAt,
    vault: { header: checkedHeader, records: checkedRecords },
  };
  return { ...body, checksum: { algorithm: "SHA-256", digest: await checksumOf(body) } };
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function exactKeys(value: Record<string, unknown>, keys: string[]): void {
  if (Object.keys(value).sort().join(",") !== [...keys].sort().join(",")) {
    throw new VaultError("E_VAULT_FORMAT");
  }
}

/** Strict, value-free validation of untrusted bundle input, including checksum. */
export async function loadBundle(text: string): Promise<VaultBundleV1> {
  if (new TextEncoder().encode(text).length > MAX_BUNDLE_BYTES) {
    throw new VaultError("E_VAULT_FORMAT");
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new VaultError("E_VAULT_FORMAT");
  }
  if (!isObject(parsed)) throw new VaultError("E_VAULT_FORMAT");
  exactKeys(parsed, ["bundleVersion", "exportedAt", "vault", "checksum"]);
  if (parsed.bundleVersion !== BUNDLE_VERSION) throw new VaultError("E_VAULT_FORMAT");
  if (typeof parsed.exportedAt !== "string" || Number.isNaN(Date.parse(parsed.exportedAt))) {
    throw new VaultError("E_VAULT_FORMAT");
  }
  if (!isObject(parsed.vault)) throw new VaultError("E_VAULT_FORMAT");
  exactKeys(parsed.vault, ["header", "records"]);
  const header = validateHeader(parsed.vault.header);
  if (!Array.isArray(parsed.vault.records)) throw new VaultError("E_VAULT_FORMAT");
  if (parsed.vault.records.length > MAX_RECORDS) throw new VaultError("E_VAULT_FORMAT");
  const records = parsed.vault.records.map((record) => validateRecord(record));
  if (new Set(records.map((record) => record.id)).size !== records.length) {
    throw new VaultError("E_VAULT_FORMAT");
  }
  if (records.some((record) => record.version !== header.formatVersion)) {
    throw new VaultError("E_VAULT_FORMAT");
  }
  if (!isObject(parsed.checksum)) throw new VaultError("E_VAULT_FORMAT");
  exactKeys(parsed.checksum, ["algorithm", "digest"]);
  if (
    parsed.checksum.algorithm !== "SHA-256" ||
    typeof parsed.checksum.digest !== "string" ||
    !/^[A-Za-z0-9_-]{43}$/.test(parsed.checksum.digest)
  ) {
    throw new VaultError("E_VAULT_FORMAT");
  }

  const body: BundleBody = {
    bundleVersion: BUNDLE_VERSION,
    exportedAt: parsed.exportedAt,
    vault: { header, records },
  };
  if ((await checksumOf(body)) !== parsed.checksum.digest) {
    throw new VaultError("E_VAULT_FORMAT");
  }
  return { ...body, checksum: { algorithm: "SHA-256", digest: parsed.checksum.digest } };
}
