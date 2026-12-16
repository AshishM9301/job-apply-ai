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

  async function saveHeader(value: unknown): Promise<VaultHeaderV1> {
    const header = validateHeader(value);
    await wrap(async () => {
      await db.meta.put(header);
    });
    return header;
  }

  async function loadHeader(): Promise<VaultHeaderV1> {
    const stored = await wrap(async () => await db.meta.get(1));
    return validateHeader(stored);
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
