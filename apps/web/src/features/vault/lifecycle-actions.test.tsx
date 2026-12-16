import "fake-indexeddb/auto";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  createVault,
  deriveKek,
  encryptRecord,
  lock as lockVault,
  unlockVault,
  type DeriveFn,
} from "@applysmart/encryption";
import { createVaultAdapter } from "./adapter";
import { createBundle } from "./bundle";
import { VaultManager } from "./vault-manager";

vi.mock("@applysmart/encryption", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@applysmart/encryption")>();
  return { ...actual, lock: vi.fn(actual.lock) };
});

const FAST = { memoryKiB: 19456, iterations: 2, parallelism: 1, hashLength: 32 };
const PHRASE_A = "SYNTHETIC_PHRASE_A";
const PHRASE_B = "SYNTHETIC_PHRASE_B";
const RECORD_A = "SYNTHETIC_RECORD_A";
const RECORD_B = "SYNTHETIC_RECORD_B";

let sequence = 0;
function uniqueName(label: string): string {
  sequence += 1;
  return `applysmart-vault-actions-${label}-${sequence}-${crypto.randomUUID()}`;
}

const fastDerive: DeriveFn = async (phrase, salt) => await deriveKek(phrase, salt, FAST);

function renderVault(name: string) {
  return render(<VaultManager options={{ derive: fastDerive, databaseName: name }} />);
}

function createWithUi(): void {
  fireEvent.change(screen.getByLabelText("New passphrase", { exact: true }), {
    target: { value: PHRASE_A },
  });
  fireEvent.change(screen.getByLabelText("Confirm passphrase"), {
    target: { value: PHRASE_A },
  });
  fireEvent.submit(screen.getByRole("button", { name: "Create vault" }).closest("form")!);
}

async function addWithUi(content: string): Promise<void> {
  fireEvent.change(screen.getByLabelText("Record content"), { target: { value: content } });
  fireEvent.submit(
    screen.getByRole("button", { name: "Add encrypted record" }).closest("form")!,
  );
  await waitFor(() => expect(screen.getByText(/Encrypted record added/)).toBeTruthy());
}

async function bundleTextFor(phrase: string, content: string, type: "profile" | "resume" = "resume") {
  const state = await createVault(phrase, fastDerive);
  const record = await encryptRecord(state.vaultKey, type, content);
  const bundle = await createBundle(state.header, [record]);
  return { text: JSON.stringify(bundle), state, record };
}

async function setBundleFile(text: string): Promise<void> {
  const input = screen.getByLabelText("Bundle file") as HTMLInputElement;
  const file = new File([text], "applysmart-vault-v1.json", { type: "application/json" });
  fireEvent.change(input, { target: { files: [file] } });
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Import bundle" }) as HTMLButtonElement).disabled,
    ).toBe(false),
  );
}

async function flushEffects(): Promise<void> {
  await act(async () => {
    await Promise.resolve();
  });
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.mocked(lockVault).mockClear();
  localStorage.clear();
  sessionStorage.clear();
});

describe("vault records, bundles, and deletion", () => {
  it("adds an encrypted record and lists metadata only", async () => {
    const name = uniqueName("add");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);

    const list = screen.getByRole("list", { name: "Encrypted records" });
    expect(list.textContent).toContain("profile");
    expect(list.textContent).not.toContain(RECORD_A);
    expect(screen.getByRole("heading", { name: "Encrypted records" })).toBeTruthy();
    expect((screen.getByLabelText("Record content") as HTMLTextAreaElement).value).toBe("");
    const adapter = createVaultAdapter(name);
    expect(await adapter.listRecords()).toHaveLength(1);
  });

  it("requires confirmation before deleting a record; cancel keeps it", async () => {
    const name = uniqueName("record-delete");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);
    const adapter = createVaultAdapter(name);
    expect(await adapter.listRecords()).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Delete record" }));
    expect(await screen.findByRole("group", { name: /Delete this profile record/ })).toBeTruthy();
    expect(await adapter.listRecords()).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await adapter.listRecords()).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Delete record" }));
    fireEvent.click(await screen.findByRole("button", { name: "Confirm delete" }));
    await waitFor(async () => expect(await adapter.listRecords()).toHaveLength(0));
    expect(await screen.findByText(/Encrypted record deleted/)).toBeTruthy();
  });

  it("exports a plaintext-free bundle with no network call", async () => {
    const fetchSpy = vi.fn(() => Promise.reject(new Error("network forbidden")));
    vi.stubGlobal("fetch", fetchSpy);
    const xhrSpy = vi.fn();
    vi.stubGlobal("XMLHttpRequest", xhrSpy);
    let captured = "";
    Object.defineProperty(URL, "createObjectURL", {
      value: (blob: Blob) => {
        captured = "pending";
        void blob.text().then((text) => {
          captured = text;
        });
        return "blob:mock";
      },
      configurable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", { value: () => {}, configurable: true });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const name = uniqueName("export");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);
    fireEvent.click(screen.getByRole("button", { name: "Export encrypted bundle" }));
    expect(await screen.findByText("Encrypted bundle exported.")).toBeTruthy();
    await waitFor(() => expect(captured).not.toBe("pending"));
    expect(captured).not.toContain(RECORD_A);
    expect(captured).not.toContain(PHRASE_A);
    expect(JSON.parse(captured).bundleVersion).toBe(1);
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(xhrSpy).not.toHaveBeenCalled();
  });

  it("replaces an existing vault only after confirmation and zeroizes the old key", async () => {
    const name = uniqueName("replace");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);
    const adapter = createVaultAdapter(name);
    const before = await adapter.loadHeader();
    const imported = await bundleTextFor(PHRASE_B, RECORD_B);
    const locksBefore = vi.mocked(lockVault).mock.calls.length;

    await setBundleFile(imported.text);
    fireEvent.change(screen.getByLabelText("Import passphrase"), {
      target: { value: PHRASE_B },
    });
    fireEvent.click(screen.getByRole("radio", { name: "Replace this vault" }));
    fireEvent.click(screen.getByRole("button", { name: "Import bundle" }));
    expect(await screen.findByRole("group", { name: /Replace this vault/ })).toBeTruthy();
    expect(await adapter.loadHeader()).toEqual(before);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm" }));

    expect(await screen.findByText("Vault replaced from encrypted bundle.")).toBeTruthy();
    const after = await adapter.loadHeader();
    expect(after).not.toEqual(before);
    const records = await adapter.listRecords();
    expect(records).toHaveLength(1);
    const reopened = await unlockVault(PHRASE_B, after, fastDerive);
    expect(await adapter.getRecord(reopened, records[0]!.id)).toBe(RECORD_B);
    expect(vi.mocked(lockVault).mock.calls.length).toBeGreaterThan(locksBefore);
  });

  it("imports a bundle into an empty vault after vault deletion", async () => {
    const name = uniqueName("empty-import");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);
    const imported = await bundleTextFor(PHRASE_A, RECORD_A);

    fireEvent.click(screen.getByRole("button", { name: "Delete vault" }));
    fireEvent.click(await screen.findByRole("button", { name: "Confirm" }));
    await screen.findByRole("heading", { name: "Create your vault" });

    await setBundleFile(imported.text);
    fireEvent.change(screen.getByLabelText("Import passphrase"), {
      target: { value: PHRASE_A },
    });
    fireEvent.click(screen.getByRole("button", { name: "Import bundle" }));
    expect(await screen.findByRole("heading", { name: "Vault unlocked" })).toBeTruthy();
    expect(await screen.findByText("Vault replaced from encrypted bundle.")).toBeTruthy();
  });

  it("rejects a wrong import phrase and a tampered bundle without writing", async () => {
    const name = uniqueName("import-fail");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);
    const adapter = createVaultAdapter(name);
    const before = await adapter.loadHeader();
    const beforeRecords = await adapter.listRecords();
    const imported = await bundleTextFor(PHRASE_B, RECORD_B);

    await setBundleFile(imported.text);
    fireEvent.change(screen.getByLabelText("Import passphrase"), {
      target: { value: "SYNTHETIC_WRONG_PHRASE" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Import bundle" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("unchanged");
    expect(await adapter.loadHeader()).toEqual(before);
    expect(await adapter.listRecords()).toEqual(beforeRecords);

    const tampered = JSON.parse(imported.text) as { checksum: { digest: string } };
    tampered.checksum.digest = "A".repeat(43);
    await setBundleFile(JSON.stringify(tampered));
    fireEvent.change(screen.getByLabelText("Import passphrase"), {
      target: { value: PHRASE_B },
    });
    fireEvent.click(screen.getByRole("button", { name: "Import bundle" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("unchanged"));
    expect(await adapter.loadHeader()).toEqual(before);
    expect(await adapter.listRecords()).toEqual(beforeRecords);
  });

  it("merges a bundle under the current key without storing the bundle header", async () => {
    const name = uniqueName("merge");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);
    const adapter = createVaultAdapter(name);
    const before = await adapter.loadHeader();
    const imported = await bundleTextFor(PHRASE_B, RECORD_B);

    await setBundleFile(imported.text);
    fireEvent.change(screen.getByLabelText("Import passphrase"), {
      target: { value: PHRASE_B },
    });
    fireEvent.click(screen.getByRole("button", { name: "Import bundle" }));
    expect(await screen.findByText("Imported 1 encrypted record(s).")).toBeTruthy();
    expect(await adapter.loadHeader()).toEqual(before);

    const records = await adapter.listRecords();
    expect(records).toHaveLength(2);
    const current = await unlockVault(PHRASE_A, before, fastDerive);
    const plaintexts = await Promise.all(
      records.map((record) => adapter.getRecord(current, record.id)),
    );
    expect(plaintexts).toContain(RECORD_A);
    expect(plaintexts).toContain(RECORD_B);
  });

  it("requires confirmation for whole-vault deletion, zeroizes, and returns to create state", async () => {
    const name = uniqueName("delete-vault");
    const { unmount } = renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);
    const adapter = createVaultAdapter(name);
    const locksBefore = vi.mocked(lockVault).mock.calls.length;

    fireEvent.click(screen.getByRole("button", { name: "Delete vault" }));
    expect(await screen.findByRole("group", { name: /Permanently delete this vault/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await adapter.hasHeader()).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Delete vault" }));
    fireEvent.click(await screen.findByRole("button", { name: "Confirm" }));
    expect(await screen.findByRole("heading", { name: "Create your vault" })).toBeTruthy();
    expect(screen.getByRole("status")).toHaveTextContent("Vault deleted.");
    expect(await adapter.hasHeader()).toBe(false);
    expect(vi.mocked(lockVault).mock.calls.length).toBe(locksBefore + 1);
    expect((vi.mocked(lockVault).mock.calls[locksBefore]![0] as { vaultKey: Uint8Array }).vaultKey.length).toBe(0);

    unmount();
    renderVault(name);
    expect(await screen.findByRole("heading", { name: "Create your vault" })).toBeTruthy();
  });

  it("clears import-passphrase and record-content fields on idle lock", async () => {
    const name = uniqueName("lock-clear");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    fireEvent.change(screen.getByLabelText("Import passphrase"), {
      target: { value: PHRASE_B },
    });
    fireEvent.change(screen.getByLabelText("Record content"), {
      target: { value: RECORD_A },
    });
    await flushEffects();
    vi.useFakeTimers();
    act(() => {
      fireEvent.pointerDown(document);
    });
    act(() => {
      vi.advanceTimersByTime(10 * 60_000);
    });
    expect(screen.getByRole("heading", { name: "Unlock your vault" })).toBeTruthy();
    vi.useRealTimers();
    fireEvent.change(screen.getByLabelText("Passphrase"), { target: { value: PHRASE_A } });
    fireEvent.submit(screen.getByRole("button", { name: "Unlock vault" }).closest("form")!);
    await screen.findByRole("heading", { name: "Vault unlocked" });
    expect((screen.getByLabelText("Import passphrase") as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("Record content") as HTMLTextAreaElement).value).toBe("");
  });

  it("writes only the numeric idle preference to web storage", async () => {
    const name = uniqueName("storage");
    renderVault(name);
    await screen.findByRole("heading", { name: "Create your vault" });
    createWithUi();
    await screen.findByRole("heading", { name: "Vault unlocked" });
    await addWithUi(RECORD_A);
    expect(Object.keys(localStorage)).toEqual([]);
    expect(Object.keys(sessionStorage)).toEqual([]);
    fireEvent.change(screen.getByLabelText("Auto-lock after"), { target: { value: "1" } });
    expect(Object.keys(localStorage)).toEqual(["applysmart.vault.idleMinutes"]);
    expect(JSON.stringify(localStorage)).not.toContain(RECORD_A);
    expect(JSON.stringify(sessionStorage)).not.toContain(PHRASE_A);
  });
});
