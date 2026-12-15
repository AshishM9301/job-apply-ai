/** Vault create, unlock, passphrase change, and best-effort lock. */

import { VaultError, fail } from "./errors";
import {
  base64urlDecode,
  base64urlEncode,
  canonicalHeaderAad,
  KEY_BYTES,
  NONCE_BYTES,
  SALT_BYTES,
  validateHeader,
  validateKdfStrength,
  type VaultHeaderV1,
} from "./format";
import { createWorkerDeriver, type DeriveFn } from "./kdf-client";
import { DEFAULT_KDF_PARAMETERS, encodePassphrase, type KdfParameters } from "./kdf";

export interface VaultState {
  header: VaultHeaderV1;
  vaultKey: Uint8Array;
  locked: boolean;
}

function randomBytes(length: number): Uint8Array {
  return crypto.getRandomValues(new Uint8Array(length));
}

async function importKek(key: Uint8Array, usages: KeyUsage[]): Promise<CryptoKey> {
  return await crypto.subtle.importKey("raw", key as BufferSource, "AES-GCM", false, usages);
}

async function wrap(
  key: Uint8Array,
  kek: Uint8Array,
  nonce: Uint8Array,
  aad: Uint8Array,
): Promise<Uint8Array> {
  const cryptoKey = await importKek(kek, ["encrypt"]);
  const result = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv: nonce as BufferSource, additionalData: aad as BufferSource },
    cryptoKey,
    key as BufferSource,
  );
  return new Uint8Array(result);
}

async function unwrap(
  ciphertext: Uint8Array,
  kek: Uint8Array,
  nonce: Uint8Array,
  aad: Uint8Array,
): Promise<Uint8Array | null> {
  const cryptoKey = await importKek(kek, ["decrypt"]);
  try {
    const result = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: nonce as BufferSource, additionalData: aad as BufferSource },
      cryptoKey,
      ciphertext as BufferSource,
    );
    return new Uint8Array(result);
  } catch {
    return null;
  }
}

export async function createVault(
  passphrase: string,
  derive: DeriveFn = createWorkerDeriver(),
  params: KdfParameters = DEFAULT_KDF_PARAMETERS,
): Promise<VaultState> {
  // Validate before any randomness, derivation, or header construction.
  const checked = validateKdfStrength({ ...params, algorithm: "argon2id" });
  const salt = randomBytes(SALT_BYTES);
  const kek = await derive(passphrase, salt, checked);
  const vaultKey = randomBytes(KEY_BYTES);
  const nonce = randomBytes(NONCE_BYTES);
  const header: VaultHeaderV1 = {
    formatVersion: 1,
    kdf: {
      algorithm: "argon2id",
      salt: base64urlEncode(salt),
      ...params,
    },
    wrappedKey: { nonce: base64urlEncode(nonce), ciphertext: "" },
    createdAt: new Date().toISOString(),
  };
  const ciphertext = await wrap(vaultKey, kek, nonce, canonicalHeaderAad(header));
  kek.fill(0);
  header.wrappedKey.ciphertext = base64urlEncode(ciphertext);
  return { header, vaultKey, locked: false };
}

export async function unlockVault(
  passphrase: string,
  value: unknown,
  derive: DeriveFn = createWorkerDeriver(),
): Promise<VaultState> {
  encodePassphrase(passphrase);
  const header = validateHeader(value);
  const salt = base64urlDecode(header.kdf.salt, SALT_BYTES);
  const nonce = base64urlDecode(header.wrappedKey.nonce, NONCE_BYTES);
  const ciphertext = base64urlDecode(header.wrappedKey.ciphertext);
  const kek = await derive(passphrase, salt, {
    memoryKiB: header.kdf.memoryKiB,
    iterations: header.kdf.iterations,
    parallelism: header.kdf.parallelism,
    hashLength: header.kdf.hashLength,
  });
  salt.fill(0);
  const vaultKey = await unwrap(ciphertext, kek, nonce, canonicalHeaderAad(header));
  kek.fill(0);
  if (vaultKey === null || vaultKey.length !== KEY_BYTES) {
    fail("E_VAULT_BAD_PASSPHRASE");
  }
  return { header, vaultKey, locked: false };
}

export async function changePassphrase(
  state: VaultState,
  passphrase: string,
  derive: DeriveFn = createWorkerDeriver(),
): Promise<VaultState> {
  if (state.locked) fail("E_VAULT_INVALID_INPUT");
  const salt = randomBytes(SALT_BYTES);
  const params = {
    memoryKiB: state.header.kdf.memoryKiB,
    iterations: state.header.kdf.iterations,
    parallelism: state.header.kdf.parallelism,
    hashLength: state.header.kdf.hashLength,
  };
  const kek = await derive(passphrase, salt, params);
  const nonce = randomBytes(NONCE_BYTES);
  const header: VaultHeaderV1 = {
    formatVersion: state.header.formatVersion,
    kdf: { algorithm: "argon2id", salt: base64urlEncode(salt), ...params },
    wrappedKey: { nonce: base64urlEncode(nonce), ciphertext: "" },
    createdAt: new Date().toISOString(),
  };
  const ciphertext = await wrap(state.vaultKey, kek, nonce, canonicalHeaderAad(header));
  kek.fill(0);
  salt.fill(0);
  header.wrappedKey.ciphertext = base64urlEncode(ciphertext);
  return { header, vaultKey: state.vaultKey, locked: false };
}

/** Best-effort zeroization; JavaScript cannot guarantee GC copies are cleared. */
export function lock(state: VaultState): void {
  state.vaultKey.fill(0);
  state.vaultKey = new Uint8Array(0);
  state.locked = true;
}

export function isVaultError(error: unknown): error is VaultError {
  return error instanceof VaultError;
}
