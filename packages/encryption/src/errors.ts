/** Stable, value-free error codes for the client-only vault. */

export type VaultErrorCode =
  | "E_VAULT_FORMAT"
  | "E_VAULT_WEAK_KDF"
  | "E_VAULT_BAD_PASSPHRASE"
  | "E_VAULT_TAMPERED"
  | "E_VAULT_KDF_FAILED"
  | "E_VAULT_INVALID_INPUT";

/** Carries only a code; never a passphrase, key, plaintext, or ciphertext. */
export class VaultError extends Error {
  readonly code: VaultErrorCode;

  constructor(code: VaultErrorCode) {
    super(code);
    this.name = "VaultError";
    this.code = code;
  }
}

export function fail(code: VaultErrorCode): never {
  throw new VaultError(code);
}
