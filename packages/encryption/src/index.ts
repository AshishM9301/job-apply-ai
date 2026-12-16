/** Public API for the client-only vault cryptography package. */

export { VaultError, type VaultErrorCode } from "./errors";
export {
  FORMAT_VERSION,
  MIN_MEMORY_KIB,
  MAX_PASSPHRASE_BYTES,
  RECORD_TYPES,
  type KdfParams,
  type RecordType,
  type VaultHeaderV1,
  type VaultRecordV1,
  validateHeader,
  validateRecord,
} from "./format";
export { deriveKek, DEFAULT_KDF_PARAMETERS, type KdfParameters } from "./kdf";
export { handleMessage, type DeriveRequest, type WorkerReply } from "./kdf.worker";
export { createWorkerDeriver, type DeriveFn } from "./kdf-client";
export {
  createVault,
  unlockVault,
  changePassphrase,
  lock,
  isVaultError,
  type VaultState,
} from "./vault";
export { deriveRecordKey, encryptRecord, decryptRecord } from "./records";
