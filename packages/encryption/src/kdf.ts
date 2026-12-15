/** Argon2id KEF derivation over an audited local WASM implementation. */

import { argon2id } from "hash-wasm";
import { fail } from "./errors";
import { MAX_PASSPHRASE_BYTES, utf8 } from "./format";

export interface KdfParameters {
  memoryKiB: number;
  iterations: number;
  parallelism: number;
  hashLength: number;
}

/** Validate passphrase input and encode it as UTF-8 without normalization. */
export function encodePassphrase(passphrase: unknown): Uint8Array {
  if (typeof passphrase !== "string" || passphrase.length === 0) {
    fail("E_VAULT_INVALID_INPUT");
  }
  const bytes = utf8(passphrase);
  if (bytes.length > MAX_PASSPHRASE_BYTES) fail("E_VAULT_INVALID_INPUT");
  return bytes;
}

/** Derive a 32-byte KEK. No fallback primitive and no custom Argon2 code. */
export async function deriveKek(
  passphrase: string,
  salt: Uint8Array,
  params: KdfParameters,
): Promise<Uint8Array> {
  const passphraseBytes = encodePassphrase(passphrase);
  let result: Uint8Array;
  try {
    const derived = await argon2id({
      password: passphraseBytes,
      salt,
      iterations: params.iterations,
      memorySize: params.memoryKiB,
      parallelism: params.parallelism,
      hashLength: params.hashLength,
      outputType: "binary" as const,
    });
    if (typeof derived === "string") fail("E_VAULT_KDF_FAILED");
    result = derived;
  } catch {
    passphraseBytes.fill(0);
    fail("E_VAULT_KDF_FAILED");
  }
  passphraseBytes.fill(0);
  if (result.length !== params.hashLength) fail("E_VAULT_KDF_FAILED");
  return result;
}

/** Test-only helper: the default parameters recorded in PRIVACY.md §5.2. */
export const DEFAULT_KDF_PARAMETERS: KdfParameters = {
  memoryKiB: 65536,
  iterations: 3,
  parallelism: 1,
  hashLength: 32,
};
