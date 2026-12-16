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

const VAULT_WARNING =
  "The vault is encrypted in your browser. If you forget your passphrase, it cannot be recovered. Clearing browser data can delete the vault.";
const OPT_IN_COPY =
  "The vault is optional. Tools work without it. Nothing is saved to it automatically.";

const STATE_HEADING: Record<VaultUiState, string> = {
  loading: "Checking your vault…",
  empty: "Create your vault",
  locked: "Unlock your vault",
  unlocked: "Vault unlocked",
  corrupt: "Vault cannot be opened",
  unavailable: "Vault storage unavailable",
};

export function VaultManager({ options }: { options?: VaultSessionOptions } = {}) {
  const session = useVaultSession(options);
  const [phrase, setPhrase] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [nextPhrase, setNextPhrase] = useState("");
  const [nextConfirmation, setNextConfirmation] = useState("");
  const statusRef = useRef<HTMLParagraphElement>(null);

  function clearFields(): void {
    setPhrase("");
    setConfirmation("");
    setNextPhrase("");
    setNextConfirmation("");
  }

  const previousStatusRef = useRef<VaultUiState>(session.status);

  useEffect(() => {
    const previous = previousStatusRef.current;
    previousStatusRef.current = session.status;
    // A lock transition from an active session (manual, idle, or pagehide)
    // drops the fields. The initial loading -> locked read is not a lock event:
    // clearing there can race with the first phrase typed after render.
    if (previous === "unlocked" && session.status === "locked") {
      clearFields();
    }
  }, [session.status]);

  useEffect(() => {
    statusRef.current?.focus();
  }, [session.status]);

  const describedBy = session.error === null ? undefined : "vault-error";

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
        </>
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
