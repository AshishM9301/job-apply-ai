/** Dexie schema v1 for the client-only vault. No module-level database access. */

import Dexie, { type Table } from "dexie";
import type { VaultHeaderV1, VaultRecordV1 } from "@applysmart/encryption";

export const VAULT_DB_NAME = "applysmart-vault";

/** The header is stored as-is; its `formatVersion` is the single meta row key. */
export class VaultDatabase extends Dexie {
  meta!: Table<VaultHeaderV1, number>;
  records!: Table<VaultRecordV1, string>;

  constructor(name: string = VAULT_DB_NAME) {
    super(name);
    this.version(1).stores({
      meta: "formatVersion",
      records: "id, type, updatedAt",
    });
  }
}

/** Adapter metadata returned by list operations; never includes ciphertext. */
export interface RecordListing {
  id: string;
  type: VaultRecordV1["type"];
  createdAt: string;
  updatedAt: string;
}
