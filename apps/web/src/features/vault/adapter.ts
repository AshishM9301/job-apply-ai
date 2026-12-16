/** Client-only vault storage adapter. Keys are arguments, never cached state. */

import {
  VaultError,
  decryptRecord,
  encryptRecord,
  validateHeader,
  validateRecord,
  type RecordType,
  type VaultHeaderV1,
  type VaultRecordV1,
  type VaultState,
} from "@applysmart/encryption";
import { VaultDatabase, type RecordListing } from "./schema";

/** Explicit header-write mode; `state` is required only for `rewrap`. */
export type SaveHeaderMode = "create" | "rewrap" | "replace";

export interface SaveHeaderOptions {
  mode: SaveHeaderMode;
  state?: VaultState;
}

function requireKey(state: VaultState): Uint8Array {
  if (
    state.locked ||
    state.vaultKey.length !== 32 ||
    state.vaultKey.every((byte) => byte === 0)
  ) {
    throw new VaultError("E_VAULT_INVALID_INPUT");
  }
  return state.vaultKey;
}

function wrap<T>(operation: () => Promise<T>): Promise<T> {
  return operation().catch(() => {
    throw new VaultError("E_VAULT_FORMAT");
  });
}

/** Create an adapter; the database is opened lazily on the first operation. */
export function createVaultAdapter(databaseName?: string) {
  const db = new VaultDatabase(databaseName);

  async function saveHeader(
    value: unknown,
    options: SaveHeaderOptions,
  ): Promise<VaultHeaderV1> {
    // Format first, then the required mode. No implicit/legacy write path exists.
    const header = validateHeader(value);
    if (
      typeof options !== "object" ||
      options === null ||
      (options.mode !== "create" && options.mode !== "rewrap" && options.mode !== "replace")
    ) {
      throw new VaultError("E_VAULT_INVALID_INPUT");
    }

    // Single-writer/single-tab assumption: the existence checks below and the
    // final write are not fenced by a lock. Dexie guarantees per-transaction
    // atomicity only; concurrent tabs must coordinate outside this adapter.
    if (options.mode === "create") {
      const existing = await wrap(() => db.meta.get(1));
      const count = await wrap(() => db.records.count());
      if (existing !== undefined || count !== 0) {
        throw new VaultError("E_VAULT_INVALID_INPUT");
      }
      await wrap(() => db.meta.put(header));
      return header;
    }

    if (options.mode === "rewrap") {
      // Check the key before any storage access.
      if (options.state === undefined) throw new VaultError("E_VAULT_INVALID_INPUT");
      const key = requireKey(options.state);
      const existing = await wrap(() => db.meta.get(1));
      if (existing === undefined) throw new VaultError("E_VAULT_INVALID_INPUT");
      const current = validateHeader(existing);
      if (current.formatVersion !== header.formatVersion) {
        throw new VaultError("E_VAULT_INVALID_INPUT");
      }
      const stored = await wrap(() => db.records.limit(1).toArray());
      const first = stored[0];
      if (first !== undefined) {
        try {
          // WebCrypto verification runs BEFORE the write transaction: Dexie
          // auto-commits when an awaited non-Dexie promise is inside a tx.
          const record = validateRecord(first);
          await decryptRecord(key, record);
        } catch {
          throw new VaultError("E_VAULT_INVALID_INPUT");
        }
      }
      await wrap(() => db.meta.put(header));
      return header;
    }

    // "replace" is explicit and irreversible: clear both stores and write the
    // header in one Dexie transaction (only Dexie promises are awaited inside).
    await wrap(async () => {
      await db.transaction("rw", db.meta, db.records, async () => {
        await db.meta.clear();
        await db.records.clear();
        await db.meta.put(header);
      });
    });
    return header;
  }

  async function loadHeader(): Promise<VaultHeaderV1> {
    const stored = await wrap(async () => await db.meta.get(1));
    return validateHeader(stored);
  }

  /**
   * Read-only existence probe. Unlike loadHeader it lets storage failures
   * propagate, so callers can tell "no header" from "storage unavailable".
   */
  async function hasHeader(): Promise<boolean> {
    const stored = await db.meta.get(1);
    return stored !== undefined;
  }

  async function putRecord(
    state: VaultState,
    type: RecordType,
    plaintext: string,
    id?: string,
  ): Promise<VaultRecordV1> {
    const key = requireKey(state);
    const record = await encryptRecord(key, type, plaintext, id);
    const validated = validateRecord(record);
    await wrap(async () => {
      await db.records.put(validated);
    });
    return validated;
  }

  async function getRecord(state: VaultState, id: string): Promise<string> {
    const key = requireKey(state);
    const stored = await wrap(async () => await db.records.get(id));
    const record = validateRecord(stored);
    return await decryptRecord(key, record);
  }

  async function listRecords(type?: RecordType): Promise<RecordListing[]> {
    const stored = await wrap(async () => {
      if (type === undefined) return await db.records.toArray();
      return await db.records.where("type").equals(type).toArray();
    });
    return stored.map((item) => {
      const record = validateRecord(item);
      return {
        id: record.id,
        type: record.type,
        createdAt: record.createdAt,
        updatedAt: record.updatedAt,
      };
    });
  }

  async function updateRecord(
    state: VaultState,
    id: string,
    plaintext: string,
  ): Promise<VaultRecordV1> {
    const key = requireKey(state);
    const stored = await wrap(async () => await db.records.get(id));
    const existing = validateRecord(stored);
    const reencrypted = validateRecord(
      await encryptRecord(key, existing.type, plaintext, id),
    );
    const updated = validateRecord({
      ...reencrypted,
      id: existing.id,
      type: existing.type,
      version: existing.version,
      createdAt: existing.createdAt,
      updatedAt: new Date(
        Math.max(Date.now(), Date.parse(existing.updatedAt) + 1),
      ).toISOString(),
    });
    await wrap(async () => {
      await db.records.put(updated);
    });
    return updated;
  }

  async function deleteRecord(id: string): Promise<void> {
    await wrap(async () => {
      await db.records.delete(id);
    });
  }

  async function clearVault(): Promise<void> {
    await wrap(async () => {
      await db.transaction("rw", db.meta, db.records, async () => {
        await db.meta.clear();
        await db.records.clear();
      });
    });
  }

  async function deleteVault(): Promise<void> {
    await wrap(async () => {
      await db.delete();
    });
  }

  function close(): void {
    db.close();
  }

  return {
    saveHeader,
    loadHeader,
    hasHeader,
    putRecord,
    getRecord,
    listRecords,
    updateRecord,
    deleteRecord,
    clearVault,
    deleteVault,
    close,
  };
}
