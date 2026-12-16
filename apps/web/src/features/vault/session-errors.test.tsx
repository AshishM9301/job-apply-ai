import "fake-indexeddb/auto";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  VaultError,
  createVault,
  deriveKek,
  lock as lockVault,
  type DeriveFn,
  type RecordType,
} from "@applysmart/encryption";
import { createVaultAdapter, type SaveHeaderOptions } from "./adapter";
import { VaultManager } from "./vault-manager";

/** Test-only switches; no production hook is added for these cases. */
const injected = vi.hoisted(() => ({ failSummary: false, failPersist: false }));

vi.mock("@applysmart/encryption", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@applysmart/encryption")>();
  return { ...actual, lock: vi.fn(actual.lock) };
});

vi.mock("./adapter", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./adapter")>();
  return {
    ...actual,
    createVaultAdapter: (databaseName?: string) => {
      const adapter = actual.createVaultAdapter(databaseName);
      return {
        ...adapter,
        listRecords: async (type?: RecordType) => {
          if (injected.failSummary) throw new VaultError("E_VAULT_FORMAT");
          return await adapter.listRecords(type);
        },
        saveHeader: async (value: unknown, options: SaveHeaderOptions) => {
          if (injected.failPersist) throw new VaultError("E_VAULT_FORMAT");
          return await adapter.saveHeader(value, options);
        },
      };
    },
  };
});

const FAST = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const PHRASE_A = "SYNTHETIC_PHRASE_A";
const PHRASE_B = "SYNTHETIC_PHRASE_B";

let sequence = 0;
function uniqueName(label: string): string {
  sequence += 1;
  return `applysmart-vault-errors-${label}-${sequence}-${crypto.randomUUID()}`;
}

const fastDerive: DeriveFn = async (phrase, salt) => await deriveKek(phrase, salt, FAST);

function renderVault(databaseName: string) {
  return render(<VaultManager options={{ derive: fastDerive, databaseName }} />);
}

function fillCreate(phrase = PHRASE_A): void {
  fireEvent.change(screen.getByLabelText("New passphrase", { exact: true }), {
    target: { value: phrase },
  });
  fireEvent.change(screen.getByLabelText("Confirm passphrase"), {
    target: { value: phrase },
  });
}

function submit(buttonName: string): void {
  fireEvent.submit(
    screen.getByRole("button", { name: buttonName }).closest("form")!,
  );
}

afterEach(() => {
  cleanup();
  injected.failSummary = false;
  injected.failPersist = false;
  vi.restoreAllMocks();
  vi.mocked(lockVault).mockClear();
  localStorage.clear();
  sessionStorage.clear();
});

describe("honest post-persist and post-unlock states", () => {
  it("reports a summary-only failure after create honestly and keeps the key usable", async () => {
    injected.failSummary = true;
    const name = uniqueName("create-summary");
    const lockCalls = vi.mocked(lockVault).mock.calls.length;
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    expect(await screen.findByRole("heading", { name: "Vault unlocked" })).toBeTruthy();
    expect(screen.getByRole("status")).toHaveTextContent("The summary could not be read.");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(vi.mocked(lockVault).mock.calls.length).toBe(lockCalls);

    injected.failSummary = false;
    expect(await createVaultAdapter(name).hasHeader()).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Lock vault" }));
    await screen.findByRole("heading", { name: "Unlock your vault" });
    fireEvent.change(screen.getByLabelText("Passphrase"), {
      target: { value: PHRASE_A },
    });
    submit("Unlock vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
  });

  it("zeroizes the fresh key and reports nothing saved when persistence fails", async () => {
    injected.failPersist = true;
    const name = uniqueName("create-persist");
    const lockCalls = vi.mocked(lockVault).mock.calls.length;
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    expect(await screen.findByRole("alert")).toHaveTextContent("Nothing was saved");
    expect(vi.mocked(lockVault).mock.calls.length).toBe(lockCalls + 1);
    const discarded = vi.mocked(lockVault).mock.calls[lockCalls]![0];
    expect(discarded.locked).toBe(true);
    expect(discarded.vaultKey.length).toBe(0);
    expect(await createVaultAdapter(name).hasHeader()).toBe(false);
  });

  it("unlocks with the correct phrase when only the summary fails", async () => {
    const name = uniqueName("unlock-summary");
    const state = await createVault(PHRASE_A, fastDerive);
    await createVaultAdapter(name).saveHeader(state.header, { mode: "create" });
    injected.failSummary = true;
    renderVault(name);
    await screen.findByRole("heading", { name: "Unlock your vault" });
    fireEvent.change(screen.getByLabelText("Passphrase"), {
      target: { value: PHRASE_A },
    });
    submit("Unlock vault");
    expect(await screen.findByRole("heading", { name: "Vault unlocked" })).toBeTruthy();
    expect(screen.getByRole("status")).toHaveTextContent("The summary could not be read.");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("reports a summary-only failure after a passphrase change honestly", async () => {
    const name = uniqueName("change-summary");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
    const before = await createVaultAdapter(name).loadHeader();
    injected.failSummary = true;

    fireEvent.change(screen.getByLabelText("New passphrase", { exact: true }), {
      target: { value: PHRASE_B },
    });
    fireEvent.change(screen.getByLabelText("Confirm new passphrase", { exact: true }), {
      target: { value: PHRASE_B },
    });
    submit("Change passphrase");
    expect(
      await screen.findByText("Passphrase changed. The summary could not be read."),
    ).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect((await createVaultAdapter(name).loadHeader()).kdf.salt).not.toBe(before.kdf.salt);
  });

  it("keeps the previous header when a passphrase-change persist fails", async () => {
    const name = uniqueName("change-persist");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    fillCreate();
    submit("Create vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
    const adapter = createVaultAdapter(name);
    const before = await adapter.loadHeader();
    injected.failPersist = true;

    fireEvent.change(screen.getByLabelText("New passphrase", { exact: true }), {
      target: { value: PHRASE_B },
    });
    fireEvent.change(screen.getByLabelText("Confirm new passphrase", { exact: true }), {
      target: { value: PHRASE_B },
    });
    submit("Change passphrase");
    expect(await screen.findByRole("alert")).toHaveTextContent("The vault is unchanged.");
    expect(await adapter.loadHeader()).toEqual(before);

    injected.failPersist = false;
    fireEvent.click(screen.getByRole("button", { name: "Lock vault" }));
    await screen.findByRole("heading", { name: "Unlock your vault" });
    fireEvent.change(screen.getByLabelText("Passphrase"), {
      target: { value: PHRASE_A },
    });
    submit("Unlock vault");
    await screen.findByRole("heading", { name: "Vault unlocked" });
  });
});
