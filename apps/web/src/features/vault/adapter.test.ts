import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import Dexie, { type Table } from "dexie";
import {
  VaultError,
  changePassphrase,
  createVault,
  deriveKek,
  lock,
  type VaultHeaderV1,
  type VaultRecordV1,
  type VaultState,
} from "@applysmart/encryption";
import { createVaultAdapter } from "./adapter";
import { VAULT_DB_NAME } from "./schema";

const FAST = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const PHRASE_A = "SYNTHETIC_PHRASE_A";
const PHRASE_B = "SYNTHETIC_PHRASE_B";

let sequence = 0;
function dbName(label: string): string {
  sequence += 1;
  return `${VAULT_DB_NAME}-test-${label}-${sequence}-${crypto.randomUUID()}`;
}

async function makeState(): Promise<VaultState> {
  return await createVault(
    PHRASE_A,
    async (phrase, salt, params) => await deriveKek(phrase, salt, params),
    FAST,
  );
}

/** Direct IndexedDB reads so tests can inspect/write raw stored envelopes. */
function openRaw(name: string): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(name);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function rawRecord(name: string, id: string): Promise<unknown> {
  const db = await openRaw(name);
  try {
    return await new Promise((resolve, reject) => {
      const request = db.transaction("records", "readonly").objectStore("records").get(id);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  } finally {
    db.close();
  }
}

async function seedRawRecord(name: string, value: unknown): Promise<void> {
  const db = await openRaw(name);
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction("records", "readwrite");
      tx.objectStore("records").put(value);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

async function seedRawHeader(name: string, value: unknown): Promise<void> {
  const db = await openRaw(name);
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction("meta", "readwrite");
      tx.objectStore("meta").put(value);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

function validEnvelope(id: string): VaultRecordV1 {
  return {
    id,
    type: "resume",
    version: 1,
    nonce: "AAAAAAAAAAAAAAAA",
    ciphertext: "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
    createdAt: "2026-01-01T00:00:00.000Z",
    updatedAt: "2026-01-01T00:00:00.000Z",
  };
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

/** Byte-level base64url helpers: never rely on string-suffix padding bits. */
function decodeBytes(encoded: string): Uint8Array {
  return new Uint8Array(Buffer.from(encoded, "base64url"));
}

function encodeBytes(bytes: Uint8Array): string {
  return Buffer.from(bytes).toString("base64url");
}

function mutatedBytes(bytes: Uint8Array, index: number): Uint8Array {
  const copy = new Uint8Array(bytes);
  copy[index] = copy[index]! ^ 0x01;
  return copy;
}

function assertMutationChanged(
  original: Uint8Array,
  mutated: Uint8Array,
  originalEncoded: string,
  mutatedEncoded: string,
): void {
  expect(Array.from(mutated)).not.toEqual(Array.from(original));
  expect(mutatedEncoded).not.toBe(originalEncoded);
  expect(Array.from(decodeBytes(mutatedEncoded))).toEqual(Array.from(mutated));
}

describe("vault storage adapter (real IndexedDB via fake-indexeddb)", () => {
  beforeEach(() => {
    expect(typeof crypto.subtle).toBe("object");
    expect(typeof crypto.randomUUID).toBe("function");
  });

  it("saves and loads a validated header byte-for-byte", async () => {
    const name = dbName("header");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    expect(await adapter.saveHeader(state.header, { mode: "create" })).toEqual(state.header);
    expect(await adapter.loadHeader()).toEqual(state.header);
    await adapter.deleteVault();
  });

  it("rejects a malformed header on save before writing", async () => {
    const adapter = createVaultAdapter(dbName("bad-header-save"));
    await expect(adapter.saveHeader({ formatVersion: 1 }, { mode: "create" })).rejects.toMatchObject({
      code: "E_VAULT_FORMAT",
    });
  });

  it("fails value-free when no header is stored", async () => {
    const adapter = createVaultAdapter(dbName("no-header"));
    await expect(adapter.loadHeader()).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
  });

  it("encrypts on put and decrypts back to the original plaintext", async () => {
    const adapter = createVaultAdapter(dbName("roundtrip"));
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const record = await adapter.putRecord(state, "resume", "SYNTHETIC_RESUME_TEXT");
    expect(record.id).toMatch(UUID);
    expect(record.version).toBe(1);
    expect(record.nonce).not.toBe("");
    expect(await adapter.getRecord(state, record.id)).toBe("SYNTHETIC_RESUME_TEXT");
    await adapter.deleteVault();
  });

  it("rejects an unknown record type before any write", async () => {
    const adapter = createVaultAdapter(dbName("bad-type"));
    const state = await makeState();
    await expect(
      adapter.putRecord(state, "bogus" as Parameters<typeof adapter.putRecord>[1], "SYNTHETIC_TEXT"),
    ).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
  });

  it("re-encrypts on update with a fresh nonce, preserving id/type/version/createdAt", async () => {
    const adapter = createVaultAdapter(dbName("update"));
    const state = await makeState();
    const first = await adapter.putRecord(state, "answer", "SYNTHETIC_ANSWER");
    const updated = await adapter.updateRecord(state, first.id, "SYNTHETIC_ANSWER");
    expect(updated.id).toBe(first.id);
    expect(updated.type).toBe(first.type);
    expect(updated.version).toBe(first.version);
    expect(updated.createdAt).toBe(first.createdAt);
    expect(updated.nonce).not.toBe(first.nonce);
    expect(updated.ciphertext).not.toBe(first.ciphertext);
    expect(Date.parse(updated.updatedAt)).toBeGreaterThan(Date.parse(first.updatedAt));
    expect(await adapter.getRecord(state, first.id)).toBe("SYNTHETIC_ANSWER");
    await adapter.deleteVault();
  });

  it("lists metadata only, optionally filtered by type, never plaintext or ciphertext", async () => {
    const adapter = createVaultAdapter(dbName("list"));
    const state = await makeState();
    await adapter.putRecord(state, "resume", "SYNTHETIC_RESUME_MARKER");
    await adapter.putRecord(state, "profile", "SYNTHETIC_PROFILE_MARKER");
    const all = await adapter.listRecords();
    expect(all).toHaveLength(2);
    for (const item of all) {
      expect(Object.keys(item).sort()).toEqual(["createdAt", "id", "type", "updatedAt"]);
      expect(JSON.stringify(item)).not.toContain("SYNTHETIC_RESUME_MARKER");
      expect(JSON.stringify(item)).not.toContain("SYNTHETIC_PROFILE_MARKER");
      expect(JSON.stringify(item)).not.toContain("ciphertext");
    }
    const resumes = await adapter.listRecords("resume");
    expect(resumes).toHaveLength(1);
    expect(resumes[0]!.type).toBe("resume");
    await adapter.deleteVault();
  });

  it("deletes one record and then clears both stores irreversibly", async () => {
    const name = dbName("delete");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const a = await adapter.putRecord(state, "resume", "SYNTHETIC_A");
    const b = await adapter.putRecord(state, "answer", "SYNTHETIC_B");
    await adapter.deleteRecord(a.id);
    expect(await adapter.listRecords()).toHaveLength(1);
    await expect(adapter.getRecord(state, a.id)).rejects.toMatchObject({
      code: "E_VAULT_FORMAT",
    });
    expect(await adapter.getRecord(state, b.id)).toBe("SYNTHETIC_B");
    await adapter.clearVault();
    const reopened = createVaultAdapter(name);
    expect(await reopened.listRecords()).toHaveLength(0);
    await expect(reopened.loadHeader()).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
    await adapter.deleteVault();
  });

  it("deletes the whole database", async () => {
    const name = dbName("delete-db");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.putRecord(state, "resume", "SYNTHETIC_TEXT");
    await adapter.deleteVault();
    const reopened = createVaultAdapter(name);
    expect(await reopened.listRecords()).toHaveLength(0);
    await adapter.deleteVault();
  });

  it("rejects keyed operations after lock before touching IndexedDB", async () => {
    const name = dbName("locked");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    const record = await adapter.putRecord(state, "profile", "SYNTHETIC_PROFILE");
    const before = await rawRecord(name, record.id);
    lock(state);
    await expect(adapter.getRecord(state, record.id)).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    await expect(adapter.putRecord(state, "profile", "SYNTHETIC_OTHER")).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    await expect(adapter.updateRecord(state, record.id, "SYNTHETIC_OTHER")).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    expect(await rawRecord(name, record.id)).toEqual(before);
    await adapter.deleteVault();
  });

  it("rejects a zeroed key before any write", async () => {
    const adapter = createVaultAdapter(dbName("zero-key"));
    const state = await makeState();
    state.vaultKey = new Uint8Array(32);
    await expect(
      adapter.putRecord(state, "resume", "SYNTHETIC_TEXT"),
    ).rejects.toMatchObject({ code: "E_VAULT_INVALID_INPUT" });
  });

  it("runs the full create/save/put/list/get/update/change-passphrase/lock/clear workflow", async () => {
    const name = dbName("workflow");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const resume = await adapter.putRecord(state, "resume", "SYNTHETIC_RESUME_A");
    const job = await adapter.putRecord(state, "job_description", "SYNTHETIC_JOB_A");
    const answer = await adapter.putRecord(state, "answer", "SYNTHETIC_ANSWER_A");
    expect(await adapter.listRecords()).toHaveLength(3);
    expect(await adapter.getRecord(state, job.id)).toBe("SYNTHETIC_JOB_A");
    await adapter.updateRecord(state, resume.id, "SYNTHETIC_RESUME_B");

    const rekeyed = await changePassphrase(
      state,
      PHRASE_B,
      async (phrase, salt, params) => await deriveKek(phrase, salt, params),
    );
    expect(rekeyed.header).not.toEqual(state.header);
    await adapter.saveHeader(rekeyed.header, { mode: "rewrap", state: rekeyed });
    expect(await adapter.loadHeader()).toEqual(rekeyed.header);
    // Records use the unchanged vault key, so they still decrypt after rekey.
    expect(await adapter.getRecord(state, resume.id)).toBe("SYNTHETIC_RESUME_B");
    expect(await adapter.getRecord(state, answer.id)).toBe("SYNTHETIC_ANSWER_A");

    lock(state);
    await expect(adapter.getRecord(state, resume.id)).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    await expect(adapter.putRecord(state, "resume", "SYNTHETIC_X")).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });
    await expect(adapter.updateRecord(state, resume.id, "SYNTHETIC_X")).rejects.toMatchObject({
      code: "E_VAULT_INVALID_INPUT",
    });

    await adapter.clearVault();
    expect(await adapter.listRecords()).toHaveLength(0);
    await adapter.deleteVault();
  });

  it("preserves header and records byte-for-byte across close and reopen", async () => {
    const name = dbName("reopen");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const record = await adapter.putRecord(state, "resume", "SYNTHETIC_REOPEN_TEXT");
    const before = await rawRecord(name, record.id);
    adapter.close();

    const reopened = createVaultAdapter(name);
    expect(await reopened.loadHeader()).toEqual(state.header);
    expect(await reopened.getRecord(state, record.id)).toBe("SYNTHETIC_REOPEN_TEXT");
    expect(await rawRecord(name, record.id)).toEqual(before);
    await reopened.deleteVault();
  });

  it("keeps ciphertext untouched across an isolated schema-version bump", async () => {
    const name = dbName("upgrade");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const record = await adapter.putRecord(state, "resume", "SYNTHETIC_UPGRADE_TEXT");
    const before = await rawRecord(name, record.id);
    adapter.close();

    // Test-only simulation on a unique database name; the production schema is unchanged.
    class UpgradeDatabase extends Dexie {
      meta!: Table<VaultHeaderV1, number>;
      records!: Table<VaultRecordV1, string>;
      constructor(db: string) {
        super(db);
        this.version(1).stores({ meta: "formatVersion", records: "id, type, updatedAt" });
        this.version(2).stores({ meta: "formatVersion", records: "id, type, updatedAt" });
      }
    }
    const upgraded = new UpgradeDatabase(name);
    expect(await upgraded.table("records").get(record.id)).toEqual(before);
    expect(await upgraded.table("meta").get(1)).toEqual(state.header);
    upgraded.close();
    await upgraded.delete();
  });

  it("fails safely on malformed, tampered, and wrong-version envelopes", async () => {
    const name = dbName("corrupt");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.listRecords(); // open with Dexie so the v1 stores exist before raw seeding
    const cases: Array<[string, unknown, string]> = [
      ["missing field", { id: crypto.randomUUID() }, "E_VAULT_FORMAT"],
      ["bad type", { ...validEnvelope(crypto.randomUUID()), type: "bogus" }, "E_VAULT_FORMAT"],
      ["non-UUID id", { ...validEnvelope("not-a-uuid") }, "E_VAULT_FORMAT"],
      ["bad nonce", { ...validEnvelope(crypto.randomUUID()), nonce: "!!!" }, "E_VAULT_FORMAT"],
      ["truncated tag", { ...validEnvelope(crypto.randomUUID()), ciphertext: "QQ" }, "E_VAULT_TAMPERED"],
      ["wrong version", { ...validEnvelope(crypto.randomUUID()), version: 2 }, "E_VAULT_FORMAT"],
    ];
    for (const [label, value, code] of cases) {
      const id = (value as VaultRecordV1).id ?? "missing";
      await seedRawRecord(name, value);
      await expect(adapter.getRecord(state, id), label).rejects.toBeInstanceOf(VaultError);
      await expect(adapter.getRecord(state, id), label).rejects.toMatchObject({ code });
    }
    await adapter.deleteVault();
  });

  it("fails safely on byte-level ciphertext mutation in all base64 length classes", async () => {
    const name = dbName("tampered-bytes");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    // (len + 16) % 3 is 0, 1, 2, and 1 respectively: all three base64 classes.
    const plaintexts = ["SY", "SYN", "SYNT", "SYNTHETIC_SECRET_TEXT"];
    for (const plaintext of plaintexts) {
      const record = await adapter.putRecord(state, "resume", plaintext);
      const stored = (await rawRecord(name, record.id)) as VaultRecordV1;
      // Non-vacuity: the unmodified envelope decrypts before any tampering.
      expect(await adapter.getRecord(state, record.id)).toBe(plaintext);
      const original = decodeBytes(stored.ciphertext);
      for (const [target, index] of [
        ["body", 0],
        ["tag", original.length - 1],
      ] as const) {
        const mutated = mutatedBytes(original, index);
        const encoded = encodeBytes(mutated);
        assertMutationChanged(original, mutated, stored.ciphertext, encoded);
        await seedRawRecord(name, { ...stored, ciphertext: encoded });
        await expect(
          adapter.getRecord(state, record.id),
          `len=${plaintext.length} target=${target}`,
        ).rejects.toMatchObject({ code: "E_VAULT_TAMPERED" });
      }
    }
    await adapter.deleteVault();
  });

  it("mutation helper always changes decoded bytes across generated ciphertext lengths", async () => {
    const name = dbName("mutation-guard");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    for (const length of [1, 2, 3, 4, 5, 7, 16, 21, 31, 64]) {
      const record = await adapter.putRecord(state, "resume", "S".repeat(length));
      const stored = (await rawRecord(name, record.id)) as VaultRecordV1;
      const original = decodeBytes(stored.ciphertext);
      for (const index of [0, original.length - 1]) {
        const mutated = mutatedBytes(original, index);
        assertMutationChanged(original, mutated, stored.ciphertext, encodeBytes(mutated));
      }
    }
    await adapter.deleteVault();
  });

  it("fails safely on a corrupted header in meta", async () => {
    const name = dbName("corrupt-header");
    const adapter = createVaultAdapter(name);
    await adapter.listRecords(); // initialize the v1 stores before raw seeding
    await seedRawHeader(name, { formatVersion: 2 });
    await expect(adapter.loadHeader()).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
    await adapter.deleteVault();
  });
});

describe("saveHeader explicit modes", () => {
  it("create succeeds only on an empty database and rejects without changing stored data", async () => {
    const name = dbName("mode-create");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    expect(await adapter.saveHeader(state.header, { mode: "create" })).toEqual(state.header);

    const other = await makeState();
    await expect(
      adapter.saveHeader(other.header, { mode: "create" }),
    ).rejects.toMatchObject({ code: "E_VAULT_INVALID_INPUT" });
    expect(await adapter.loadHeader()).toEqual(state.header);
    expect(await adapter.listRecords()).toHaveLength(0);

    const name2 = dbName("mode-create-records");
    const adapter2 = createVaultAdapter(name2);
    await adapter2.putRecord(state, "resume", "SYNTHETIC_CREATE_RECORD");
    const firstId = (await adapter2.listRecords())[0]!.id;
    const before = await rawRecord(name2, firstId);
    await expect(
      adapter2.saveHeader(state.header, { mode: "create" }),
    ).rejects.toMatchObject({ code: "E_VAULT_INVALID_INPUT" });
    expect(await rawRecord(name2, firstId)).toEqual(before);
    await expect(adapter2.loadHeader()).rejects.toMatchObject({ code: "E_VAULT_FORMAT" });
    await adapter2.clearVault();
    expect(await adapter2.saveHeader(state.header, { mode: "create" })).toEqual(state.header);
    await adapter.deleteVault();
    await adapter2.deleteVault();
  });

  it("rewrap after changePassphrase keeps records decryptable with the same vault key", async () => {
    const adapter = createVaultAdapter(dbName("mode-rewrap"));
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const record = await adapter.putRecord(state, "answer", "SYNTHETIC_REWRAP_TEXT");
    const rekeyed = await changePassphrase(
      state,
      PHRASE_B,
      async (phrase, salt, params) => await deriveKek(phrase, salt, params),
    );
    expect(
      await adapter.saveHeader(rekeyed.header, { mode: "rewrap", state: rekeyed }),
    ).toEqual(rekeyed.header);
    expect(await adapter.loadHeader()).toEqual(rekeyed.header);
    expect(await adapter.getRecord(state, record.id)).toBe("SYNTHETIC_REWRAP_TEXT");
    await adapter.deleteVault();
  });

  it("rewrap with a different vault key rejects without writing the new header", async () => {
    const name = dbName("mode-rewrap-foreign");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const record = await adapter.putRecord(state, "resume", "SYNTHETIC_FOREIGN_TEXT");
    const foreign = await makeState();
    await expect(
      adapter.saveHeader(foreign.header, { mode: "rewrap", state: foreign }),
    ).rejects.toMatchObject({ code: "E_VAULT_INVALID_INPUT" });
    expect(await adapter.loadHeader()).toEqual(state.header);
    expect(await adapter.getRecord(state, record.id)).toBe("SYNTHETIC_FOREIGN_TEXT");
    await adapter.deleteVault();
  });

  it("rewrap rejects a locked or zeroed state before any write", async () => {
    const name = dbName("mode-rewrap-locked");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const record = await adapter.putRecord(state, "resume", "SYNTHETIC_LOCKED_TEXT");
    const before = await rawRecord(name, record.id);
    const header = (await makeState()).header;

    const lockedState = await makeState();
    lock(lockedState);
    await expect(
      adapter.saveHeader(header, { mode: "rewrap", state: lockedState }),
    ).rejects.toMatchObject({ code: "E_VAULT_INVALID_INPUT" });
    expect(await adapter.loadHeader()).toEqual(state.header);
    expect(await rawRecord(name, record.id)).toEqual(before);

    const zeroed = await makeState();
    zeroed.vaultKey = new Uint8Array(32);
    await expect(
      adapter.saveHeader(header, { mode: "rewrap", state: zeroed }),
    ).rejects.toMatchObject({ code: "E_VAULT_INVALID_INPUT" });
    expect(await adapter.loadHeader()).toEqual(state.header);
    await adapter.deleteVault();
  });

  it("rewrap with no records but an existing header succeeds", async () => {
    const adapter = createVaultAdapter(dbName("mode-rewrap-empty"));
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const rekeyed = await changePassphrase(
      state,
      PHRASE_B,
      async (phrase, salt, params) => await deriveKek(phrase, salt, params),
    );
    expect(
      await adapter.saveHeader(rekeyed.header, { mode: "rewrap", state: rekeyed }),
    ).toEqual(rekeyed.header);
    expect(await adapter.loadHeader()).toEqual(rekeyed.header);
    expect(await adapter.listRecords()).toHaveLength(0);
    await adapter.deleteVault();
  });

  it("replace clears both stores and writes the new header", async () => {
    const name = dbName("mode-replace");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    const record = await adapter.putRecord(state, "resume", "SYNTHETIC_REPLACE_TEXT");
    const other = await makeState();
    expect(await adapter.saveHeader(other.header, { mode: "replace" })).toEqual(other.header);
    expect(await adapter.listRecords()).toHaveLength(0);
    expect(await rawRecord(name, record.id)).toBeUndefined();
    expect(await adapter.loadHeader()).toEqual(other.header);
    await adapter.deleteVault();
  });

  it("rejects a missing mode and a rewrap without state", async () => {
    const adapter = createVaultAdapter(dbName("mode-invalid"));
    const state = await makeState();
    await expect(
      adapter.saveHeader(state.header, {} as Parameters<typeof adapter.saveHeader>[1]),
    ).rejects.toMatchObject({ code: "E_VAULT_INVALID_INPUT" });
    const other = await makeState();
    await expect(
      adapter.saveHeader(other.header, { mode: "rewrap" }),
    ).rejects.toMatchObject({ code: "E_VAULT_INVALID_INPUT" });
  });
});
