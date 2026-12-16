import { test, expect, type Page } from "@playwright/test";

const ORIGIN = "http://127.0.0.1:3100";
const PHRASE_A = "SYNTHETIC_PHRASE_A";
const PHRASE_B = "SYNTHETIC_PHRASE_B";
const WARNING =
  "The vault is encrypted in your browser. If you forget your passphrase, it cannot be recovered. Clearing browser data can delete the vault.";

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
  await expect(page.getByRole("status")).toBeAttached();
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
  await expect(page.getByRole("status")).toHaveText("Vault locked.");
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
  await expect(page.getByRole("status")).toHaveText("Vault locked after inactivity.");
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
  expect(await page.getByText("Encrypted records")).toBeVisible();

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
  await page.clock.fastForward(10 * 60_000);
  await expect(page.getByRole("heading", { name: "Unlock your vault" })).toBeVisible();
  await expect(page.getByRole("status")).toHaveText("Vault locked after inactivity.");
  expect(await page.getByLabel("Passphrase").inputValue()).toBe("");

  await unlockInUi(page, PHRASE_A);
  expect(await page.getByLabel("New passphrase", { exact: true }).inputValue()).toBe("");
  expect(await page.getByLabel("Confirm new passphrase", { exact: true }).inputValue()).toBe("");
});

test("no destructive vault control is exposed in T-042", async ({ page }) => {
  await createVaultInUi(page);
  for (const pattern of [/delete/i, /replace/i, /import/i, /export/i, /clear/i]) {
    expect(await page.getByRole("button", { name: pattern }).count()).toBe(0);
  }
});
