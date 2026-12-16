import "fake-indexeddb/auto";
import { describe, expect, it } from "vitest";
import { existsSync, readFileSync, readdirSync, unlinkSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { tmpdir } from "node:os";
import {
  createVault,
  deriveKek,
  validateHeader,
  type VaultRecordV1,
  type VaultState,
} from "@applysmart/encryption";
import { createVaultAdapter } from "./adapter";
import { VAULT_DB_NAME } from "./schema";

const FAST = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const PHRASE = "SYNTHETIC_PHRASE_ATREST";
const MARKER = "SYNTHETIC_PLAINTEXT_MARKER_ZQ";

let sequence = 0;
function dbName(label: string): string {
  sequence += 1;
  return `${VAULT_DB_NAME}-test-${label}-${sequence}-${crypto.randomUUID()}`;
}

async function makeState(): Promise<VaultState> {
  return await createVault(
    PHRASE,
    async (phrase, salt, params) => await deriveKek(phrase, salt, params),
    FAST,
  );
}

function openRaw(name: string): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(name);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function dumpStores(name: string): Promise<{ meta: unknown[]; records: unknown[] }> {
  const db = await openRaw(name);
  try {
    const read = (store: string): Promise<unknown[]> =>
      new Promise((resolve, reject) => {
        const request = db.transaction(store, "readonly").objectStore(store).getAll();
        request.onsuccess = () => resolve(request.result as unknown[]);
        request.onerror = () => reject(request.error);
      });
    return { meta: await read("meta"), records: await read("records") };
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

const cwd = process.cwd();
const webRoot = basename(cwd) === "web" ? cwd : join(cwd, "apps", "web");
const repoRoot = dirname(dirname(webRoot));
const testDir = join(webRoot, "src", "features", "vault");

function allFiles(dir: string): string[] {
  if (!existsSync(dir)) return [];
  const found: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) found.push(...allFiles(path));
    else if (/\.(ts|tsx)$/.test(entry.name)) found.push(path);
  }
  return found;
}

function containsImport(text: string): boolean {
  return /@applysmart\/encryption|features\/vault/.test(text);
}

describe("vault storage security boundaries", () => {
  it("stores only ciphertext/header fields at rest (no plaintext, passphrase, or key bytes)", async () => {
    const name = dbName("at-rest");
    const adapter = createVaultAdapter(name);
    const state = await makeState();
    await adapter.saveHeader(state.header, { mode: "create" });
    await adapter.putRecord(state, "resume", MARKER);
    await adapter.putRecord(state, "profile", "SYNTHETIC_PROFILE_MARKER_ZQ");

    const dump = await dumpStores(name);
    const serialized = JSON.stringify(dump);
    expect(serialized).not.toContain(MARKER);
    expect(serialized).not.toContain(PHRASE);
    expect(serialized).not.toContain(Buffer.from(state.vaultKey).toString("base64url"));
    expect(dump.meta).toHaveLength(1);
    expect(validateHeader(dump.meta[0])).toEqual(state.header);
    expect(Object.keys(dump.meta[0] as object).sort()).toEqual([
      "createdAt",
      "formatVersion",
      "kdf",
      "wrappedKey",
    ]);
    expect(dump.records).toHaveLength(2);
    for (const record of dump.records as VaultRecordV1[]) {
      expect(Object.keys(record).sort()).toEqual([
        "ciphertext",
        "createdAt",
        "id",
        "nonce",
        "type",
        "updatedAt",
        "version",
      ]);
      expect(record.ciphertext).not.toContain(MARKER);
    }
    await adapter.deleteVault();
  });

  it("the at-rest inspection would detect plaintext if it were present (negative fixture)", async () => {
    const name = dbName("at-rest-negative");
    const adapter = createVaultAdapter(name);
    await adapter.listRecords(); // initialize the v1 stores
    await seedRawRecord(name, {
      id: crypto.randomUUID(),
      type: "resume",
      version: 1,
      nonce: "AAAAAAAAAAAAAAAA",
      ciphertext: MARKER,
      createdAt: "2026-01-01T00:00:00.000Z",
      updatedAt: "2026-01-01T00:00:00.000Z",
    });
    expect(JSON.stringify(await dumpStores(name))).toContain(MARKER);
    await adapter.deleteVault();
  });

  it("contains no forbidden network/logging/storage APIs in vault source", () => {
    const forbidden = [
      "fetch(",
      "XMLHttpRequest",
      "WebSocket",
      "sendBeacon",
      "EventSource",
      "sessionStorage",
      "console.",
      "process.env",
      "eval(",
      "new Function",
    ];
    const sources = allFiles(testDir).filter(
      (path) => !path.endsWith(".test.ts") && !path.endsWith(".test.tsx"),
    );
    expect(sources.length).toBeGreaterThan(0);
    for (const path of sources) {
      const text = readFileSync(path, "utf8");
      for (const token of forbidden) {
        expect(text.includes(token), `${path} contains ${token}`).toBe(false);
      }
      // T-042 authorizes exactly one persisted value: the numeric idle
      // timeout under this fixed key. No other localStorage use is allowed.
      for (const line of text.split(/\r?\n/)) {
        if (!line.includes("localStorage")) continue;
        expect(line, `${path}: unapproved storage key`).toContain(
          "applysmart.vault.idleMinutes",
        );
      }
    }
  });

  it("has no server, tRPC, or job-feature imports in the vault UI", () => {
    const banned = [/@\/server\//, /next\/headers/, /server-only/, /@trpc\//, /features\/job/];
    const dirs = [testDir, join(webRoot, "src", "app", "(vault)")];
    for (const dir of dirs) {
      const sources = allFiles(dir).filter(
        (path) => !path.endsWith(".test.ts") && !path.endsWith(".test.tsx"),
      );
      for (const path of sources) {
        const text = readFileSync(path, "utf8");
        for (const pattern of banned) {
          expect(pattern.test(text), `${path} matches ${pattern}`).toBe(false);
        }
      }
    }
  });

  it("has no server/AI imports of the encryption package or vault feature (with negative fixture)", () => {
    const targets = [
      join(webRoot, "src", "server"),
      join(webRoot, "src", "app", "api"),
      join(repoRoot, "services", "ai", "src"),
      join(repoRoot, "services", "ai", "evals"),
    ];
    for (const dir of targets) {
      for (const path of allFiles(dir)) {
        expect(containsImport(readFileSync(path, "utf8")), path).toBe(false);
      }
    }
    // Negative fixture proves the scanner detects a seeded import.
    const seeded = join(tmpdir(), `t041-import-fixture-${crypto.randomUUID()}.ts`);
    writeFileSync(seeded, 'import "@applysmart/encryption";\n');
    try {
      expect(containsImport(readFileSync(seeded, "utf8"))).toBe(true);
    } finally {
      unlinkSync(seeded);
    }
  });

  it("added dependencies introduce no install/postinstall scripts", () => {
    const manifests = [
      join(repoRoot, "package.json"),
      join(webRoot, "package.json"),
      join(webRoot, "node_modules", "dexie", "package.json"),
      join(webRoot, "node_modules", "fake-indexeddb", "package.json"),
    ];
    for (const manifest of manifests) {
      if (!existsSync(manifest)) continue;
      const scripts = JSON.parse(readFileSync(manifest, "utf8")).scripts ?? {};
      expect(scripts.install).toBeUndefined();
      expect(scripts.postinstall).toBeUndefined();
      expect(scripts.preinstall).toBeUndefined();
    }
  });
});
