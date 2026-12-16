/** Client-only vault storage feature. Never import from server code. */

export {
  createVaultAdapter,
  type SaveHeaderMode,
  type SaveHeaderOptions,
} from "./adapter";
export { useVaultSession } from "./session";
export type {
  VaultUiState,
  VaultSession,
  VaultSessionOptions,
  IdleMinutes,
} from "./session";
export { VAULT_DB_NAME, VaultDatabase, type RecordListing } from "./schema";
