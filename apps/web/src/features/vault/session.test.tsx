import "fake-indexeddb/auto";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  createVault,
  deriveKek,
  lock as lockVault,
  unlockVault,
  type DeriveFn,
} from "@applysmart/encryption";
import { createVaultAdapter } from "./adapter";
import { VaultManager } from "./vault-manager";

vi.mock("@applysmart/encryption", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@applysmart/encryption")>();
  return { ...actual, lock: vi.fn(actual.lock) };
});

const FAST = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const PHRASE_A = "SYNTHETIC_PHRASE_A";
const PHRASE_B = "SYNTHETIC_PHRASE_B";
const WARNING =
  "The vault is encrypted in your browser. If you forget your passphrase, it cannot be recovered. Clearing browser data can delete the vault.";

let sequence = 0;
function uniqueName(label: string): string {
  sequence += 1;
  return `applysmart-vault-ui-${label}-${sequence}-${crypto.randomUUID()}`;
}

const fastDerive: DeriveFn = async (phrase, salt) => await deriveKek(phrase, salt, FAST);

function renderVault(databaseName: string, derive: DeriveFn = fastDerive) {
  return render(<VaultManager options={{ derive, databaseName }} />);
}

function fillCreate(phrase = PHRASE_A, confirmation = phrase): void {
  fireEvent.change(screen.getByLabelText("New passphrase"), { target: { value: phrase } });
  fireEvent.change(screen.getByLabelText("Confirm passphrase"), {
    target: { value: confirmation },
  });
}

function submit(buttonName: string): void {
  const button = screen.getByRole("button", { name: buttonName });
  fireEvent.submit(button.closest("form")!);
}

/** Flush pending passive effects (e.g. auto-lock listener attachment). */
async function flushEffects(): Promise<void> {
  await act(async () => {
    await Promise.resolve();
  });
}

async function seedRawHeader(name: string, value: unknown): Promise<void> {
  const adapter = createVaultAdapter(name);
  await adapter.listRecords(); // initialize the v1 stores
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open(name);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction("meta", "readwrite");
      tx.objectStore("meta").put(value);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.mocked(lockVault).mockClear();
  localStorage.clear();
  sessionStorage.clear();
});

describe("vault lifecycle UI", () => {
  it("shows an empty state with the verbatim warning and opt-in copy", async () => {
    const name = uniqueName("empty");
    renderVault(name);
    expect(await screen.findByRole("heading", { name: "Create your vault" })).toBeTruthy();
    expect(screen.getByText(WARNING)).toBeTruthy();
    expect(
      screen.getByText("The vault is optional. Tools work without it. Nothing is saved to it automatically."),
    ).toBeTruthy();
    expect(screen.getByLabelText("New passphrase")).toBeTruthy();
    expect(screen.getByLabelText("Confirm passphrase")).toBeTruthy();
  });

  it("shows a locked state when a valid header exists", async () => {
    const name = uniqueName("locked-initial");
    const state = await createVault(PHRASE_A, fastDerive);
    await createVaultAdapter(name).saveHeader(state.header, { mode: "create" });
    renderVault(name);
    expect(await screen.findByRole("heading", { name: "Unlock your vault" })).toBeTruthy();
    expect(screen.getByLabelText("Passphrase")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Create vault" })).toBeNull();
  });

  it("shows a corrupt state for a malformed header and never offers creation", async () => {
    const name = uniqueName("corrupt");
    await seedRawHeader(name, {
      formatVersion: 1,
      kdf: { algorithm: "argon2i" },
      wrappedKey: {},
      createdAt: "not-a-date",
    });
    renderVault(name);
    expect(await screen.findByRole("heading", { name: "Vault cannot be opened" })).toBeTruthy();
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Create vault" })).toBeNull();
  });

  it("shows an unavailable state when storage access fails", async () => {
    vi.spyOn(indexedDB, "open").mockImplementation(() => {
      throw new Error("blocked");
    });
    renderVault(uniqueName("unavailable"));
    expect(
      await screen.findByRole("heading", { name: "Vault storage unavailable" }),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Create vault" })).toBeNull();
  });

  it("creates a vault, persists a validated header, and unlocks the UI", async () => {
    const name = uniqueName("create");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    expect(await screen.findByRole("heading", { name: "Vault unlocked" })).toBeTruthy();

    const adapter = createVaultAdapter(name);
    const header = await adapter.loadHeader();
    expect(header.formatVersion).toBe(1);
    expect(header.kdf.algorithm).toBe("argon2id");
    expect(await adapter.hasHeader()).toBe(true);
    expect(screen.getByText("Vault created. It locks again when you leave.")).toBeTruthy();
  });

  it("refuses creation when only records exist, without overwriting anything", async () => {
    const name = uniqueName("orphan");
    const state = await createVault(PHRASE_A, fastDerive);
    const adapter = createVaultAdapter(name);
    const record = await adapter.putRecord(state, "profile", "SYNTHETIC_ORPHAN_TEXT");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was saved");
    expect(await adapter.hasHeader()).toBe(false);
    expect(await adapter.getRecord(state, record.id)).toBe("SYNTHETIC_ORPHAN_TEXT");
    expect(screen.queryByRole("heading", { name: "Vault unlocked" })).toBeNull();
  });

  it("rejects empty, mismatched, and oversized phrases before deriving", async () => {
    renderVault(uniqueName("bad-phrase"));
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate("", "");
    submit("Create vault");
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter a passphrase.");

    fillCreate(PHRASE_A, PHRASE_B);
    submit("Create vault");
    expect(await screen.findByRole("alert")).toHaveTextContent("do not match");

    fillCreate("S".repeat(1025));
    submit("Create vault");
    expect(await screen.findByRole("alert")).toHaveTextContent("too long");
  });

  it("zeroizes a freshly created key and reports failure when persistence rejects", async () => {
    const name = uniqueName("persist-fail");
    const state = await createVault(PHRASE_A, fastDerive);
    const adapter = createVaultAdapter(name);
    await adapter.putRecord(state, "profile", "SYNTHETIC_BLOCK_TEXT");
    const before = vi.mocked(lockVault).mock.calls.length;
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was saved");
    expect(vi.mocked(lockVault).mock.calls.length).toBe(before + 1);
    const discarded = vi.mocked(lockVault).mock.calls[before]![0];
    expect(discarded.locked).toBe(true);
    expect(discarded.vaultKey.length).toBe(0);
    expect(await adapter.hasHeader()).toBe(false);
  });

  it("unlocks with the right phrase, shows a safe alert for a wrong one, and stays locked", async () => {
    const name = uniqueName("unlock");
    const state = await createVault(PHRASE_A, fastDerive);
    await createVaultAdapter(name).saveHeader(state.header, { mode: "create" });
    renderVault(name);
    await screen.findByRole("heading", { name: "Unlock your vault" });

    fireEvent.change(screen.getByLabelText("Passphrase"), {
      target: { value: "SYNTHETIC_WRONG_PHRASE" },
    });
    submit("Unlock vault");
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect passphrase.");
    expect(screen.getByRole("heading", { name: "Unlock your vault" })).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Passphrase"), { target: { value: PHRASE_A } });
    submit("Unlock vault");
    expect(await screen.findByRole("heading", { name: "Vault unlocked" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("manually lock zeroizes the key, returns to locked, and clears the passphrase field", async () => {
    const name = uniqueName("manual-lock");
    const state = await createVault(PHRASE_A, fastDerive);
    await createVaultAdapter(name).saveHeader(state.header, { mode: "create" });
    const before = vi.mocked(lockVault).mock.calls.length;
    renderVault(name);
    await screen.findByRole("heading", { name: "Unlock your vault" });
    fireEvent.change(screen.getByLabelText("Passphrase"), { target: { value: PHRASE_A } });
    submit("Unlock vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });

    fireEvent.click(screen.getByRole("button", { name: "Lock vault" }));
    expect(await screen.findByRole("heading", { name: "Unlock your vault" })).toBeTruthy();
    expect(vi.mocked(lockVault).mock.calls.length).toBe(before + 1);
    const locked = vi.mocked(lockVault).mock.calls[before]![0];
    expect(locked.locked).toBe(true);
    expect(locked.vaultKey.length).toBe(0);
    expect((screen.getByLabelText("Passphrase") as HTMLInputElement).value).toBe("");
    expect(screen.getByRole("status")).toHaveTextContent("Vault locked.");
  });

  it("auto-locks at 10:00, stays locked at 9:59, and resets on activity", async () => {
    const name = uniqueName("auto-lock");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await flushEffects(); // ensure auto-lock listeners are attached
    vi.useFakeTimers();
    act(() => {
      fireEvent.pointerDown(document); // schedule the timeout under fake timers
    });

    act(() => {
      vi.advanceTimersByTime(9 * 60_000 + 59_000);
    });
    expect(screen.getByRole("heading", { name: "Vault unlocked" })).toBeTruthy();

    act(() => {
      fireEvent.pointerDown(document);
      vi.advanceTimersByTime(9 * 60_000);
    });
    expect(screen.getByRole("heading", { name: "Vault unlocked" })).toBeTruthy();

    act(() => {
      vi.advanceTimersByTime(60_000);
    });
    expect(screen.getByRole("heading", { name: "Unlock your vault" })).toBeTruthy();
    expect(screen.getByRole("status")).toHaveTextContent("Vault locked after inactivity.");
  });

  it("honours a 1-minute idle preset", async () => {
    const name = uniqueName("one-minute");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });

    fireEvent.change(screen.getByLabelText("Auto-lock after"), { target: { value: "1" } });
    await flushEffects(); // ensure auto-lock listeners are attached
    vi.useFakeTimers();
    act(() => {
      fireEvent.pointerDown(document); // reschedule at 1 minute under fake timers
    });
    act(() => {
      vi.advanceTimersByTime(59_000);
    });
    expect(screen.getByRole("heading", { name: "Vault unlocked" })).toBeTruthy();
    act(() => {
      vi.advanceTimersByTime(1_000);
    });
    expect(screen.getByRole("heading", { name: "Unlock your vault" })).toBeTruthy();
    expect(JSON.parse(localStorage.getItem("applysmart.vault.idleMinutes") ?? "0")).toBe(1);
  });

  it("locks when the tab becomes visible after more than the timeout elapsed", async () => {
    const name = uniqueName("visibility");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await flushEffects(); // ensure auto-lock listeners are attached
    vi.useFakeTimers();
    act(() => {
      fireEvent.pointerDown(document);
    });

    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    act(() => {
      vi.advanceTimersByTime(11 * 60_000);
      visibility.mockReturnValue("visible");
      fireEvent(document, new Event("visibilitychange"));
    });
    expect(screen.getByRole("heading", { name: "Unlock your vault" })).toBeTruthy();
  });

  it("clears the auto-lock timer on unmount", async () => {
    const name = uniqueName("unmount");
    const { unmount } = renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await flushEffects(); // ensure auto-lock listeners are attached
    vi.useFakeTimers();
    act(() => {
      fireEvent.pointerDown(document); // schedule a fake timer before unmount
    });
    const before = vi.mocked(lockVault).mock.calls.length;
    unmount();
    act(() => {
      vi.advanceTimersByTime(60 * 60_000);
    });
    expect(vi.mocked(lockVault).mock.calls.length).toBe(before);
  });

  it("changes the passphrase with a seeded record and never locks the shared key", async () => {
    const name = uniqueName("change-phrase");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });

    const adapter = createVaultAdapter(name);
    const firstHeader = await adapter.loadHeader();
    const original = await unlockVault(PHRASE_A, firstHeader, fastDerive);
    const record = await adapter.putRecord(original, "profile", "SYNTHETIC_REWRAP_RECORD");
    const lockCallsBefore = vi.mocked(lockVault).mock.calls.length;

    fireEvent.change(screen.getByLabelText("New passphrase"), { target: { value: PHRASE_B } });
    fireEvent.change(screen.getByLabelText("Confirm new passphrase"), {
      target: { value: PHRASE_B },
    });
    submit("Change passphrase");
    expect(await screen.findByText("Passphrase changed. Your records are unchanged.")).toBeTruthy();

    const nextHeader = await adapter.loadHeader();
    expect(nextHeader).not.toEqual(firstHeader);
    expect(nextHeader.kdf.salt).not.toBe(firstHeader.kdf.salt);
    expect(vi.mocked(lockVault).mock.calls.length).toBe(lockCallsBefore);

    const reopened = await unlockVault(PHRASE_B, nextHeader, fastDerive);
    expect(await adapter.getRecord(reopened, record.id)).toBe("SYNTHETIC_REWRAP_RECORD");
    await expect(unlockVault(PHRASE_A, nextHeader, fastDerive)).rejects.toMatchObject({
      code: "E_VAULT_BAD_PASSPHRASE",
    });
  });

  it("writes only the numeric idle preference to web storage", async () => {
    renderVault(uniqueName("preference"));
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
    fireEvent.change(screen.getByLabelText("Auto-lock after"), { target: { value: "5" } });

    expect(Object.keys(localStorage)).toEqual(["applysmart.vault.idleMinutes"]);
    expect(localStorage.getItem("applysmart.vault.idleMinutes")).toBe("5");
    expect(JSON.stringify(Object.fromEntries(Object.entries(localStorage)))).not.toContain(PHRASE_A);
    expect(Object.keys(sessionStorage)).toEqual([]);
    expect(await waitFor(() => screen.getByLabelText("Auto-lock after"))).toHaveValue("5");
  });

  it("provides labels, live announcements, pending state, and alert errors", async () => {
    let release: (() => void) | undefined;
    const slowDerive: DeriveFn = async (phrase, salt) =>
      await new Promise<Uint8Array>((resolve) => {
        release = () => {
          void deriveKek(phrase, salt, FAST).then(resolve);
        };
      });
    renderVault(uniqueName("a11y"), slowDerive);
    await screen.findByRole("heading", { name: "Create your vault" });

    for (const label of ["New passphrase", "Confirm passphrase"]) {
      const input = screen.getByLabelText(label);
      expect(input.getAttribute("id")).not.toBeNull();
      expect(document.querySelector(`label[for="${input.id}"]`)).not.toBeNull();
    }
    fillCreate();
    submit("Create vault");
    const button = screen.getByRole("button", { name: "Create vault" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByRole("status")).toHaveTextContent("Creating your vault");
    expect(release).toBeDefined();
    await act(async () => {
      release!();
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(await screen.findByRole("heading", { name: "Vault unlocked" })).toBeTruthy();
    expect(screen.getByRole("status")).toHaveTextContent("Vault created");
    expect(screen.getByRole("status").getAttribute("aria-live")).toBe("polite");

    fireEvent.click(screen.getByRole("button", { name: "Lock vault" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Vault locked.");
  });

  it("idle auto-lock clears the change form and the unlock field", async () => {
    const name = uniqueName("idle-clear");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });

    fireEvent.change(screen.getByLabelText("New passphrase", { exact: true }), {
      target: { value: PHRASE_B },
    });
    fireEvent.change(screen.getByLabelText("Confirm new passphrase"), {
      target: { value: PHRASE_B },
    });
    await flushEffects(); // ensure auto-lock listeners are attached
    vi.useFakeTimers();
    act(() => {
      fireEvent.pointerDown(document);
    });
    act(() => {
      vi.advanceTimersByTime(10 * 60_000);
    });
    expect(screen.getByRole("heading", { name: "Unlock your vault" })).toBeTruthy();
    expect((screen.getByLabelText("Passphrase") as HTMLInputElement).value).toBe("");

    vi.useRealTimers();
    fireEvent.change(screen.getByLabelText("Passphrase"), {
      target: { value: PHRASE_A },
    });
    submit("Unlock vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
    expect(
      (screen.getByLabelText("New passphrase", { exact: true }) as HTMLInputElement).value,
    ).toBe("");
    expect((screen.getByLabelText("Confirm new passphrase") as HTMLInputElement).value).toBe(
      "",
    );
  });

  it("manual lock clears passphrase fields typed into the change form", async () => {
    const name = uniqueName("manual-clear");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });

    fireEvent.change(screen.getByLabelText("New passphrase", { exact: true }), {
      target: { value: PHRASE_B },
    });
    fireEvent.click(screen.getByRole("button", { name: "Lock vault" }));
    await screen.findByRole("heading", { name: "Unlock your vault" });
    fireEvent.change(screen.getByLabelText("Passphrase"), {
      target: { value: PHRASE_A },
    });
    submit("Unlock vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
    expect(
      (screen.getByLabelText("New passphrase", { exact: true }) as HTMLInputElement).value,
    ).toBe("");
  });

});
