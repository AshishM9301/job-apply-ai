"use client";

/** Accessible, client-only controls for the vault lifecycle. All key material
 * stays inside useVaultSession; this component renders metadata and notices only. */

import { useEffect, useRef, useState } from "react";
import {
  IDLE_PRESETS,
  useVaultSession,
  type IdleMinutes,
  type VaultSessionOptions,
  type VaultUiState,
} from "./session";
import { RECORD_TYPES, type RecordType } from "@applysmart/encryption";

const VAULT_WARNING =
  "The vault is encrypted in your browser. If you forget your passphrase, it cannot be recovered. Clearing browser data can delete the vault.";
const OPT_IN_COPY =
  "The vault is optional. Tools work without it. Nothing is saved to it automatically.";
const DELETE_WARNING =
  "The vault and all its records in this browser will be permanently deleted. This cannot be undone. Encrypted exports are outside ApplySmart's control and must be deleted separately.";

const STATE_HEADING: Record<VaultUiState, string> = {
  loading: "Checking your vault…",
  empty: "Create your vault",
  locked: "Unlock your vault",
  unlocked: "Vault unlocked",
  corrupt: "Vault cannot be opened",
  unavailable: "Vault storage unavailable",
};

type Confirmation =
  | { kind: "record"; id: string; type: string }
  | { kind: "vault" }
  | { kind: "replace" }
  | null;

export function VaultManager({ options }: { options?: VaultSessionOptions } = {}) {
  const session = useVaultSession(options);
  const [phrase, setPhrase] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [nextPhrase, setNextPhrase] = useState("");
  const [nextConfirmation, setNextConfirmation] = useState("");
  const [importPhrase, setImportPhrase] = useState("");
  const [recordContent, setRecordContent] = useState("");
  const [recordType, setRecordType] = useState<RecordType>("profile");
  const [bundleText, setBundleText] = useState<string | null>(null);
  const [importMode, setImportMode] = useState<"merge" | "replace">("merge");
  const [pendingConfirm, setPendingConfirm] = useState<Confirmation>(null);
  const statusRef = useRef<HTMLParagraphElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const confirmationRef = useRef<HTMLDivElement>(null);

  function clearFields(): void {
    setPhrase("");
    setConfirmation("");
    setNextPhrase("");
    setNextConfirmation("");
    setImportPhrase("");
    setRecordContent("");
    setBundleText(null);
    setPendingConfirm(null);
    if (fileInputRef.current !== null) fileInputRef.current.value = "";
  }

  const previousStatusRef = useRef<VaultUiState>(session.status);

  useEffect(() => {
    const previous = previousStatusRef.current;
    previousStatusRef.current = session.status;
    // A lock transition from an active session (manual, idle, or pagehide)
    // drops every transient passphrase/content field.
    if (previous === "unlocked" && session.status === "locked") {
      clearFields();
    }
  }, [session.status]);

  useEffect(() => {
    statusRef.current?.focus();
  }, [session.status]);

  useEffect(() => {
    if (pendingConfirm !== null) confirmationRef.current?.focus();
  }, [pendingConfirm]);

  const describedBy = session.error === null ? undefined : "vault-error";
  const importControls = (
    <div className="flex flex-col gap-2 rounded border px-3 py-2">
      <label htmlFor="vault-bundle-file">Bundle file</label>
      <input
        id="vault-bundle-file"
        ref={fileInputRef}
        type="file"
        accept="application/json,.json"
        aria-describedby={describedBy}
        onChange={async (event) => {
          const file = event.target.files?.[0];
          setBundleText(file === undefined ? null : await file.text());
        }}
      />
      <label htmlFor="vault-import-phrase">Import passphrase</label>
      <input
        id="vault-import-phrase"
        type="password"
        autoComplete="off"
        value={importPhrase}
        onChange={(event) => setImportPhrase(event.target.value)}
        aria-describedby={describedBy}
        className="rounded border px-2 py-1"
      />
      {session.status === "unlocked" && (
        <fieldset className="flex flex-col">
          <legend>Import mode</legend>
          <label htmlFor="vault-mode-merge">
            <input
              id="vault-mode-merge"
              type="radio"
              name="vault-import-mode"
              checked={importMode === "merge"}
              onChange={() => setImportMode("merge")}
            />{" "}
            Merge into current vault
          </label>
          <label htmlFor="vault-mode-replace">
            <input
              id="vault-mode-replace"
              type="radio"
              name="vault-import-mode"
              checked={importMode === "replace"}
              onChange={() => setImportMode("replace")}
            />{" "}
            Replace this vault
          </label>
        </fieldset>
      )}
      <button
        type="button"
        disabled={session.busy || bundleText === null}
        onClick={async () => {
          if (bundleText === null) return;
          if (session.status === "unlocked" && importMode === "replace") {
            setPendingConfirm({ kind: "replace" });
            return;
          }
          const mode = session.status === "empty" ? "replace" : importMode;
          await session.importBundle(bundleText, importPhrase, mode);
          setImportPhrase("");
          setBundleText(null);
          if (fileInputRef.current !== null) fileInputRef.current.value = "";
        }}
        className="rounded border px-3 py-2 disabled:opacity-50"
      >
        Import bundle
      </button>
    </div>
  );

  return (
    <section className="flex flex-col gap-4">
      <h2 className="text-xl font-semibold">{STATE_HEADING[session.status]}</h2>
      <p
        ref={statusRef}
        role="status"
        aria-live="polite"
        tabIndex={-1}
        className="min-h-6 rounded bg-[var(--muted)] px-3 py-2"
      >
        {session.notice}
      </p>
      {session.error !== null && (
        <p role="alert" id="vault-error" className="rounded border px-3 py-2">
          {session.error}
        </p>
      )}

      <div className="flex flex-col gap-1 rounded border px-3 py-2 text-sm">
        <p>{VAULT_WARNING}</p>
        <p>{OPT_IN_COPY}</p>
      </div>

      {session.status === "empty" && (
        <>
          <form
            className="flex flex-col gap-2"
            onSubmit={async (event) => {
              event.preventDefault();
              await session.create(phrase, confirmation);
              clearFields();
            }}
          >
            <label htmlFor="vault-new-phrase">New passphrase</label>
            <input
              id="vault-new-phrase"
              type="password"
              autoComplete="new-password"
              value={phrase}
              onChange={(event) => setPhrase(event.target.value)}
              aria-describedby={describedBy}
              className="rounded border px-2 py-1"
            />
            <label htmlFor="vault-confirm-phrase">Confirm passphrase</label>
            <input
              id="vault-confirm-phrase"
              type="password"
              autoComplete="new-password"
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
              aria-describedby={describedBy}
              className="rounded border px-2 py-1"
            />
            <button
              type="submit"
              disabled={session.busy}
              className="rounded bg-[var(--foreground)] px-3 py-2 text-[var(--background)] disabled:opacity-50"
            >
              Create vault
            </button>
          </form>
          <h3 className="text-lg font-semibold">Import an encrypted vault bundle</h3>
          {importControls}
        </>
      )}

      {session.status === "locked" && (
        <form
          className="flex flex-col gap-2"
          onSubmit={async (event) => {
            event.preventDefault();
            await session.unlock(phrase);
            setPhrase("");
          }}
        >
          <label htmlFor="vault-phrase">Passphrase</label>
          <input
            id="vault-phrase"
            type="password"
            autoComplete="current-password"
            value={phrase}
            onChange={(event) => setPhrase(event.target.value)}
            aria-describedby={describedBy}
            className="rounded border px-2 py-1"
          />
          <button
            type="submit"
            disabled={session.busy}
            className="rounded bg-[var(--foreground)] px-3 py-2 text-[var(--background)] disabled:opacity-50"
          >
            Unlock vault
          </button>
        </form>
      )}

      {session.status === "unlocked" && (
        <>
          <dl className="grid grid-cols-2 gap-1 rounded border px-3 py-2 text-sm">
            <dt>Created</dt>
            <dd>{session.summary?.createdAt ?? "unavailable"}</dd>
            <dt>Format version</dt>
            <dd>{session.summary?.formatVersion ?? "unavailable"}</dd>
            <dt>Key derivation</dt>
            <dd>{session.summary?.kdfSummary ?? "unavailable"}</dd>
            <dt>Encrypted records</dt>
            <dd>{session.summary?.recordCount ?? "unavailable"}</dd>
          </dl>

          <label htmlFor="vault-idle">Auto-lock after</label>
          <select
            id="vault-idle"
            value={session.idleMinutes}
            onChange={(event) =>
              session.setIdleMinutes(Number(event.target.value) as IdleMinutes)
            }
            className="rounded border px-2 py-1"
          >
            {IDLE_PRESETS.map((minutes) => (
              <option key={minutes} value={minutes}>
                {minutes} minute{minutes === 1 ? "" : "s"}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => {
              session.lockNow();
              clearFields();
            }}
            className="rounded border px-3 py-2"
          >
            Lock vault
          </button>

          <form
            className="flex flex-col gap-2"
            onSubmit={async (event) => {
              event.preventDefault();
              await session.changePhrase(nextPhrase, nextConfirmation);
              setNextPhrase("");
              setNextConfirmation("");
            }}
          >
            <label htmlFor="vault-next-phrase">New passphrase</label>
            <input
              id="vault-next-phrase"
              type="password"
              autoComplete="new-password"
              value={nextPhrase}
              onChange={(event) => setNextPhrase(event.target.value)}
              aria-describedby={describedBy}
              className="rounded border px-2 py-1"
            />
            <label htmlFor="vault-next-confirm">Confirm new passphrase</label>
            <input
              id="vault-next-confirm"
              type="password"
              autoComplete="new-password"
              value={nextConfirmation}
              onChange={(event) => setNextConfirmation(event.target.value)}
              aria-describedby={describedBy}
              className="rounded border px-2 py-1"
            />
            <button
              type="submit"
              disabled={session.busy}
              className="rounded border px-3 py-2 disabled:opacity-50"
            >
              Change passphrase
            </button>
          </form>

          <h3 className="text-lg font-semibold">Encrypted records</h3>
          <ul aria-label="Encrypted records" className="flex flex-col gap-1">
            {session.records.map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-2">
                <span>
                  {item.type} · {item.createdAt}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    setPendingConfirm({ kind: "record", id: item.id, type: item.type })
                  }
                  className="rounded border px-2 py-1"
                >
                  Delete record
                </button>
              </li>
            ))}
          </ul>
          <form
            className="flex flex-col gap-2"
            onSubmit={async (event) => {
              event.preventDefault();
              await session.addRecord(recordType, recordContent);
              setRecordContent("");
            }}
          >
            <label htmlFor="vault-record-type">Record type</label>
            <select
              id="vault-record-type"
              value={recordType}
              onChange={(event) => setRecordType(event.target.value as RecordType)}
              className="rounded border px-2 py-1"
            >
              {RECORD_TYPES.map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
            <label htmlFor="vault-record-content">Record content</label>
            <textarea
              id="vault-record-content"
              value={recordContent}
              onChange={(event) => setRecordContent(event.target.value)}
              aria-describedby={describedBy}
              className="rounded border px-2 py-1"
            />
            <button
              type="submit"
              disabled={session.busy}
              className="rounded border px-3 py-2 disabled:opacity-50"
            >
              Add encrypted record
            </button>
          </form>

          <button
            type="button"
            disabled={session.busy}
            onClick={async () => {
              const exported = await session.prepareExport();
              if (exported === null) return;
              const url = URL.createObjectURL(
                new Blob([exported.json], { type: "application/json" }),
              );
              const anchor = document.createElement("a");
              anchor.href = url;
              anchor.download = exported.filename;
              anchor.click();
              URL.revokeObjectURL(url);
            }}
            className="rounded border px-3 py-2 disabled:opacity-50"
          >
            Export encrypted bundle
          </button>

          <h3 className="text-lg font-semibold">Import an encrypted vault bundle</h3>
          {importControls}

          <button
            type="button"
            onClick={() => setPendingConfirm({ kind: "vault" })}
            className="rounded border px-3 py-2"
          >
            Delete vault
          </button>
        </>
      )}

      {pendingConfirm !== null && (
        <div
          ref={confirmationRef}
          role="group"
          aria-labelledby="vault-confirm-title"
          aria-describedby="vault-confirm-detail"
          tabIndex={-1}
          className="flex flex-col gap-2 rounded border px-3 py-2"
        >
          <h3 id="vault-confirm-title" className="font-semibold">
            {pendingConfirm.kind === "record"
              ? `Delete this ${pendingConfirm.type} record?`
              : pendingConfirm.kind === "vault"
                ? "Permanently delete this vault?"
                : "Replace this vault with the imported bundle?"}
          </h3>
          <p id="vault-confirm-detail">
            {pendingConfirm.kind === "vault"
              ? DELETE_WARNING
              : pendingConfirm.kind === "replace"
                ? `The existing vault and all its records will be replaced and cannot be recovered. ${DELETE_WARNING}`
                : "This encrypted record will be permanently removed."}
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setPendingConfirm(null)}
              className="rounded border px-3 py-2"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={session.busy}
              onClick={async () => {
                const target = pendingConfirm;
                setPendingConfirm(null);
                if (target.kind === "record") {
                  await session.deleteRecord(target.id);
                } else if (target.kind === "vault") {
                  await session.deleteVault();
                  clearFields();
                } else if (bundleText !== null) {
                  await session.importBundle(bundleText, importPhrase, "replace");
                  setImportPhrase("");
                  setBundleText(null);
                  if (fileInputRef.current !== null) fileInputRef.current.value = "";
                }
              }}
              className="rounded border px-3 py-2"
            >
              {pendingConfirm.kind === "record" ? "Confirm delete" : "Confirm"}
            </button>
          </div>
        </div>
      )}

      {(session.status === "corrupt" || session.status === "unavailable") && (
        <p role="alert" className="rounded border px-3 py-2">
          {session.status === "corrupt"
            ? "An existing vault was found but its header cannot be validated. It was left untouched; no vault was created."
            : "Browser storage is blocked. The vault was not created and nothing was changed."}
        </p>
      )}
    </section>
  );
}
