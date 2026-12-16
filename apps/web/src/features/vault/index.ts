/** Client-only vault storage feature. Never import from server code. */

export { createVaultAdapter } from "./adapter";
export { VAULT_DB_NAME, VaultDatabase, type RecordListing } from "./schema";
