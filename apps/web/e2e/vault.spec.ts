import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const ORIGIN = "http://127.0.0.1:3100";
const PHRASE_A = "SYNTHETIC_PHRASE_A";
const PHRASE_B = "SYNTHETIC_PHRASE_B";
const RECORD_A = "SYNTHETIC_RECORD_A";
const RECORD_B = "SYNTHETIC_RECORD_B";
const WARNING =
  "The vault is encrypted in your browser. If you forget your passphrase, it cannot be recovered. Clearing browser data can delete the vault.";

const BUNDLE_FILE = {
  name: "applysmart-vault-v1.json",
  mimeType: "application/json",
};

async function createVaultInUi(page: Page, phrase = PHRASE_A): Promise<number> {
  const started = Date.now();
  await page.goto("/vault");
  await expect(page.getByRole("heading", { name: "Create your vault" })).toBeVisible();
  await page.getByLabel("New passphrase").fill(phrase);
  await page.getByLabel("Confirm passphrase").fill(phrase);
  await page.getByRole("button", { name: "Create vault" }).click();
  await expect(page.getByRole("heading", { name: "Vault unlocked" })).toBeVisible({
    timeout: 30_000,
  });
  return Date.now() - started;
}

async function unlockInUi(page: Page, phrase: string): Promise<void> {
  await page.getByLabel("Passphrase").fill(phrase);
  await page.getByRole("button", { name: "Unlock vault" }).click();
  await expect(page.getByRole("heading", { name: "Vault unlocked" })).toBeVisible({
    timeout: 30_000,
  });
}

async function addRecord(page: Page, content: string): Promise<void> {
  await page.getByLabel("Record type").selectOption("resume");
  await page.getByLabel("Record content").fill(content);
  await page.getByRole("button", { name: "Add encrypted record" }).click();
  await expect(page.getByRole("main").getByRole("status")).toContainText("Encrypted record added.");
}

async function exportBundle(page: Page): Promise<string> {
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export encrypted bundle" }).click(),
  ]);
  const path = await download.path();
  return readFileSync(path, "utf8");
}

async function importBundle(
  page: Page,
  text: string,
  phrase: string,
  mode: "merge" | "replace" = "merge",
): Promise<void> {
  await page.getByLabel("Bundle file").setInputFiles({ ...BUNDLE_FILE, buffer: Buffer.from(text) });
  await page.getByLabel("Import passphrase").fill(phrase);
  if (mode === "replace" && (await page.getByRole("radio", { name: "Replace this vault" }).count()) > 0) {
    await page.getByRole("radio", { name: "Replace this vault" }).check();
  }
  await page.getByRole("button", { name: "Import bundle" }).click();
  if (mode === "replace") {
    const confirm = page.getByRole("group", { name: /Replace this vault/ });
    if (await confirm.count()) {
      await page.getByRole("button", { name: "Confirm" }).click();
    }
  }
}

async function dumpMeta(page: Page): Promise<Array<{ kdf: { salt: string }; [key: string]: unknown }>> {
  return await page.evaluate(async () => {
    const db = await new Promise<IDBDatabase>((resolve, reject) => {
      const request = indexedDB.open("applysmart-vault");
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    try {
      return await new Promise<Array<{ kdf: { salt: string }; [key: string]: unknown }>>(
        (resolve, reject) => {
          const request = db.transaction("meta", "readonly").objectStore("meta").getAll();
          request.onsuccess = () => resolve(request.result as never);
          request.onerror = () => reject(request.error);
        },
      );
    } finally {
      db.close();
    }
  });
}

test("/vault loads with opt-in copy, the verbatim warning, and keyboard access", async ({
  page,
}) => {
  await page.goto("/vault");
  await expect(page.getByRole("heading", { level: 1, name: "Your vault" })).toBeVisible();
  await expect(page.getByText(WARNING)).toBeVisible();
  await expect(
    page.getByText("The vault is optional. Tools work without it. Nothing is saved to it automatically."),
  ).toBeVisible();

  const input = page.getByLabel("New passphrase");
  await input.focus();
  await expect(input).toBeFocused();
  await expect(page.getByRole("main").getByRole("status")).toBeAttached();
  await expect(page.getByRole("link", { name: "Vault" })).toBeVisible();
});

test("creation stays client-only and stores only the validated header", async ({ page }) => {
  const requests: Array<{ url: string; body: string | null }> = [];
  page.on("request", (request) => {
    requests.push({ url: request.url(), body: request.postData() ?? null });
  });

  const createMs = await createVaultInUi(page);
  console.log(`T042_BROWSER_CREATE_MS=${createMs}`);

  expect(requests.length).toBeGreaterThan(0);
  for (const request of requests) {
    if (!/^https?:/i.test(request.url)) continue;
    expect(new URL(request.url).origin, request.url).toBe(ORIGIN);
    expect(request.body ?? "", request.url).not.toContain(PHRASE_A);
  }

  const webStorage = await page.evaluate(() =>
    JSON.stringify({ local: { ...localStorage }, session: { ...sessionStorage } }),
  );
  expect(webStorage).not.toContain(PHRASE_A);

  const dump = await dumpMeta(page);
  expect(dump).toHaveLength(1);
  expect(Object.keys(dump[0]!).sort()).toEqual([
    "createdAt",
    "formatVersion",
    "kdf",
    "wrappedKey",
  ]);
  expect(JSON.stringify(dump)).not.toContain(PHRASE_A);
});

test("reload locks the vault; a wrong phrase alerts and the right one unlocks", async ({
  page,
}) => {
  await createVaultInUi(page);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Unlock your vault" })).toBeVisible();

  await page.getByLabel("Passphrase").fill("SYNTHETIC_WRONG_PHRASE");
  await page.getByRole("button", { name: "Unlock vault" }).click();
  await expect(page.locator("#vault-error")).toHaveText("Incorrect passphrase.");
  await expect(page.getByRole("heading", { name: "Unlock your vault" })).toBeVisible();

  await unlockInUi(page, PHRASE_A);
});

test("manual lock returns to locked and unlocking again works", async ({ page }) => {
  await createVaultInUi(page);
  await page.getByRole("button", { name: "Lock vault" }).click();
  await expect(page.getByRole("heading", { name: "Unlock your vault" })).toBeVisible();
  await expect(page.getByRole("main").getByRole("status")).toHaveText("Vault locked.");
  expect((await page.getByLabel("Passphrase").inputValue()) === "").toBe(true);
  await unlockInUi(page, PHRASE_A);
});

test("idle auto-lock fires at the 1-minute preset and announces the transition", async ({
  page,
}) => {
  await page.goto("/vault");
  await page.clock.install();
  await expect(page.getByRole("heading", { name: "Create your vault" })).toBeVisible();
  await page.getByLabel("New passphrase").fill(PHRASE_A);
  await page.getByLabel("Confirm passphrase").fill(PHRASE_A);
  await page.getByRole("button", { name: "Create vault" }).click();
  await expect(page.getByRole("heading", { name: "Vault unlocked" })).toBeVisible({
    timeout: 30_000,
  });

  await page.getByLabel("Auto-lock after").selectOption("1");
  await page.clock.fastForward(60_000);
  await expect(page.getByRole("heading", { name: "Unlock your vault" })).toBeVisible();
  await expect(page.getByRole("main").getByRole("status")).toHaveText("Vault locked after inactivity.");
  await unlockInUi(page, PHRASE_A);
});

test("passphrase change rewraps the header and replaces the old phrase", async ({ page }) => {
  await createVaultInUi(page);
  const before = await dumpMeta(page);
  const saltBefore = before[0]!.kdf.salt;

  await page.getByLabel("New passphrase", { exact: true }).fill(PHRASE_B);
  await page.getByLabel("Confirm new passphrase", { exact: true }).fill(PHRASE_B);
  await page.getByRole("button", { name: "Change passphrase" }).click();
  await expect(page.getByText("Passphrase changed. Your records are unchanged.")).toBeVisible({
    timeout: 30_000,
  });

  const after = await dumpMeta(page);
  expect(after).toHaveLength(1);
  expect(after[0]!.kdf.salt).not.toBe(saltBefore);
  await expect(page.getByRole("heading", { name: "Encrypted records" })).toBeVisible();

  await page.getByRole("button", { name: "Lock vault" }).click();
  await expect(page.getByRole("heading", { name: "Unlock your vault" })).toBeVisible();
  await page.getByLabel("Passphrase").fill(PHRASE_A);
  await page.getByRole("button", { name: "Unlock vault" }).click();
  await expect(page.locator("#vault-error")).toHaveText("Incorrect passphrase.");
  await unlockInUi(page, PHRASE_B);
});

test("idle auto-lock clears passphrase fields from the earlier session", async ({ page }) => {
  await page.goto("/vault");
  await page.clock.install();
  await expect(page.getByRole("heading", { name: "Create your vault" })).toBeVisible();
  await page.getByLabel("New passphrase").fill(PHRASE_A);
  await page.getByLabel("Confirm passphrase").fill(PHRASE_A);
  await page.getByRole("button", { name: "Create vault" }).click();
  await expect(page.getByRole("heading", { name: "Vault unlocked" })).toBeVisible({
    timeout: 30_000,
  });

  await page.getByLabel("New passphrase", { exact: true }).fill(PHRASE_B);
  await page.getByLabel("Confirm new passphrase", { exact: true }).fill(PHRASE_B);
  await page.getByLabel("Import passphrase").fill(PHRASE_B);
  await page.getByLabel("Record content").fill(RECORD_A);
  await page.clock.fastForward(10 * 60_000);
  await expect(page.getByRole("heading", { name: "Unlock your vault" })).toBeVisible();
  await expect(page.getByRole("main").getByRole("status")).toHaveText("Vault locked after inactivity.");
  expect(await page.getByLabel("Passphrase").inputValue()).toBe("");

  await unlockInUi(page, PHRASE_A);
  expect(await page.getByLabel("New passphrase", { exact: true }).inputValue()).toBe("");
  expect(await page.getByLabel("Confirm new passphrase", { exact: true }).inputValue()).toBe("");
  expect(await page.getByLabel("Import passphrase").inputValue()).toBe("");
  expect(await page.getByLabel("Record content").inputValue()).toBe("");
});

async function vaultDatabaseAbsent(page: Page): Promise<boolean> {
  return await page.evaluate(async () => {
    const databases = await indexedDB.databases();
    return !databases.some((entry) => entry.name === "applysmart-vault");
  });
}

test("adds an encrypted record and shows metadata without plaintext", async ({ page }) => {
  await createVaultInUi(page);
  await addRecord(page, RECORD_A);
  const list = page.getByRole("list", { name: "Encrypted records" });
  await expect(list.locator("li")).toHaveCount(1);
  await expect(list).toContainText("resume");
  expect(await list.textContent()).not.toContain(RECORD_A);
  expect(await page.getByLabel("Record content").inputValue()).toBe("");
});

test("export downloads a versioned encrypted bundle with no plaintext", async ({ page }) => {
  const requests: string[] = [];
  page.on("request", (request) => requests.push(request.url()));
  await createVaultInUi(page);
  await addRecord(page, RECORD_A);
  const text = await exportBundle(page);
  const bundle = JSON.parse(text) as {
    bundleVersion: number;
    vault: { header: unknown; records: unknown[] };
    checksum: { algorithm: string; digest: string };
  };
  expect(bundle.bundleVersion).toBe(1);
  expect(bundle.vault.records).toHaveLength(1);
  expect(bundle.checksum.algorithm).toBe("SHA-256");
  expect(text).not.toContain(RECORD_A);
  expect(text).not.toContain(PHRASE_A);
  await expect(page.getByRole("main").getByRole("status")).toContainText("Encrypted bundle exported.");
  for (const url of requests) {
    if (/^https?:/i.test(url)) expect(new URL(url).origin).toBe(ORIGIN);
  }
});

test("record deletion is confirmation-gated and survives reload", async ({ page }) => {
  await createVaultInUi(page);
  await addRecord(page, RECORD_A);
  const list = page.getByRole("list", { name: "Encrypted records" });
  await expect(list.locator("li")).toHaveCount(1);

  await page.getByRole("button", { name: "Delete record" }).click();
  await expect(page.getByRole("group", { name: /Delete this resume record/ })).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(list.locator("li")).toHaveCount(1);

  await page.getByRole("button", { name: "Delete record" }).click();
  await page.getByRole("button", { name: "Confirm delete" }).click();
  await expect(list.locator("li")).toHaveCount(0);
  await expect(page.getByRole("main").getByRole("status")).toContainText("Encrypted record deleted.");

  await page.reload();
  await unlockInUi(page, PHRASE_A);
  await expect(
    page.getByRole("list", { name: "Encrypted records" }).locator("li"),
  ).toHaveCount(0);
});

test("whole-vault deletion is confirmation-gated and removes the database", async ({ page }) => {
  await createVaultInUi(page);
  await addRecord(page, RECORD_A);

  await page.getByRole("button", { name: "Delete vault" }).click();
  await expect(page.getByRole("group", { name: /Permanently delete this vault/ })).toBeVisible();
  await expect(
    page.getByText(/Encrypted exports are outside ApplySmart's control/),
  ).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("heading", { name: "Vault unlocked" })).toBeVisible();

  await page.getByRole("button", { name: "Delete vault" }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("heading", { name: "Create your vault" })).toBeVisible();
  await expect(page.getByRole("main").getByRole("status")).toHaveText("Vault deleted.");
  expect(await vaultDatabaseAbsent(page)).toBe(true);
  const storage = await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }));
  expect(storage).not.toContain(RECORD_A);
  expect(storage).not.toContain(PHRASE_A);

  await page.reload();
  await expect(page.getByRole("heading", { name: "Create your vault" })).toBeVisible();
});

test("replace import restores a deleted vault from its encrypted bundle", async ({ page }) => {
  await createVaultInUi(page);
  await addRecord(page, RECORD_A);
  const bundle = await exportBundle(page);

  await page.getByRole("button", { name: "Delete vault" }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("heading", { name: "Create your vault" })).toBeVisible();

  await importBundle(page, bundle, PHRASE_A, "replace");
  await expect(page.getByRole("heading", { name: "Vault unlocked" })).toBeVisible({
    timeout: 30_000,
  });
  await expect(
    page.getByRole("list", { name: "Encrypted records" }).locator("li"),
  ).toHaveCount(1);
  const dump = await dumpMeta(page);
  expect(dump).toHaveLength(1);
});

test("wrong import phrase and tampered bundle leave the vault unchanged", async ({ page }) => {
  await createVaultInUi(page);
  await addRecord(page, RECORD_A);
  const bundle = await exportBundle(page);
  const list = page.getByRole("list", { name: "Encrypted records" });
  const before = await dumpMeta(page);

  await importBundle(page, bundle, "SYNTHETIC_WRONG_PHRASE", "merge");
  await expect(page.locator("#vault-error")).toContainText("unchanged");
  await expect(list.locator("li")).toHaveCount(1);

  const tampered = JSON.parse(bundle) as { checksum: { digest: string } };
  tampered.checksum.digest = "A".repeat(43);
  await importBundle(page, JSON.stringify(tampered), PHRASE_A, "merge");
  await expect(page.locator("#vault-error")).toContainText("unchanged");
  await expect(list.locator("li")).toHaveCount(1);
  expect(await dumpMeta(page)).toEqual(before);
});

test("merge import re-encrypts records under the current vault key", async ({ page }) => {
  await createVaultInUi(page);
  await addRecord(page, RECORD_A);
  const bundle = await exportBundle(page);

  await page.getByRole("button", { name: "Delete vault" }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await createVaultInUi(page, PHRASE_B);
  await addRecord(page, RECORD_B);

  await importBundle(page, bundle, PHRASE_A, "merge");
  await expect(page.getByRole("main").getByRole("status")).toContainText("Imported 1 encrypted record(s).");
  const list = page.getByRole("list", { name: "Encrypted records" });
  await expect(list.locator("li")).toHaveCount(2);

  await page.reload();
  await unlockInUi(page, PHRASE_B);
  await expect(
    page.getByRole("list", { name: "Encrypted records" }).locator("li"),
  ).toHaveCount(2);
  const merged = await exportBundle(page);
  expect(merged).not.toContain(RECORD_A);
  expect(merged).not.toContain(RECORD_B);
});

test("new vault controls are labelled and confirmations capture focus", async ({ page }) => {
  await createVaultInUi(page);
  await addRecord(page, RECORD_A);
  for (const label of [
    "Record type",
    "Record content",
    "Bundle file",
    "Import passphrase",
    "Auto-lock after",
  ]) {
    await expect(page.getByLabel(label)).toBeVisible();
  }
  await expect(page.getByRole("radio", { name: "Merge into current vault" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Replace this vault" })).toBeVisible();

  await page.getByRole("button", { name: "Delete record" }).click();
  const panel = page.getByRole("group", { name: /Delete this resume record/ });
  await expect(panel).toBeFocused();
  await expect(page.getByRole("button", { name: "Cancel" })).toBeVisible();
});
