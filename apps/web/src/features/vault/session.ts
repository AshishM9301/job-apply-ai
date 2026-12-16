"use client";

/** Client-only vault lifecycle state machine. No key, passphrase, or plaintext
 * is stored in React state; the live VaultState stays in a ref for this tab. */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  VaultError,
  changePassphrase,
  createVault,
  createWorkerDeriver,
  decryptRecord,
  isVaultError,
  lock as lockVault,
  unlockVault,
  type DeriveFn,
  type RecordType,
  type VaultHeaderV1,
  type VaultState,
} from "@applysmart/encryption";
import { createVaultAdapter } from "./adapter";
import { BUNDLE_FILENAME, createBundle, loadBundle } from "./bundle";
import type { RecordListing } from "./schema";

export type VaultUiState =
  | "loading"
  | "empty"
  | "locked"
  | "unlocked"
  | "corrupt"
  | "unavailable";

export const IDLE_PRESETS = [1, 5, 10] as const;
export type IdleMinutes = (typeof IDLE_PRESETS)[number];
const DEFAULT_IDLE_MINUTES: IdleMinutes = 10;
const MAX_PHRASE_BYTES = 1024;

function readIdleMinutes(): IdleMinutes {
  try {
    const raw = globalThis.localStorage.getItem("applysmart.vault.idleMinutes");
    const parsed = Number(raw);
    return IDLE_PRESETS.find((value) => value === parsed) ?? DEFAULT_IDLE_MINUTES;
  } catch {
    return DEFAULT_IDLE_MINUTES;
  }
}

function writeIdleMinutes(value: IdleMinutes): void {
  try {
    globalThis.localStorage.setItem("applysmart.vault.idleMinutes", String(value));
  } catch {
    // Private mode: the validated preference stays in memory for this tab.
  }
}

function phraseProblem(phrase: string, confirmation?: string): string | null {
  if (phrase.length === 0) return "Enter a passphrase.";
  if (new TextEncoder().encode(phrase).length > MAX_PHRASE_BYTES) {
    return "The passphrase is too long.";
  }
  if (confirmation !== undefined && phrase !== confirmation) {
    return "The passphrases do not match.";
  }
  return null;
}

export interface VaultSessionOptions {
  /** Direct deriver for deterministic tests; production uses the Worker. */
  derive?: DeriveFn;
  /** Unique database name for isolated tests. */
  databaseName?: string;
}

export interface VaultSummary {
  createdAt: string;
  formatVersion: number;
  kdfSummary: string;
  recordCount: number;
}

export interface VaultSession {
  status: VaultUiState;
  error: string | null;
  notice: string;
  busy: boolean;
  idleMinutes: IdleMinutes;
  summary: VaultSummary | null;
  records: RecordListing[];
  create(phrase: string, confirmation: string): Promise<void>;
  unlock(phrase: string): Promise<void>;
  lockNow(reason?: "manual" | "idle" | "pagehide"): void;
  changePhrase(next: string, confirmation: string): Promise<void>;
  setIdleMinutes(value: IdleMinutes): void;
  addRecord(type: RecordType, content: string): Promise<void>;
  deleteRecord(id: string): Promise<void>;
  prepareExport(): Promise<{ json: string; filename: string } | null>;
  importBundle(
    text: string,
    phrase: string,
    mode: "replace" | "merge",
  ): Promise<void>;
  deleteVault(): Promise<void>;
}

export function useVaultSession(options: VaultSessionOptions = {}): VaultSession {
  const [status, setStatus] = useState<VaultUiState>("loading");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [idleMinutes, setIdleMinutesState] = useState<IdleMinutes>(DEFAULT_IDLE_MINUTES);
  const [summary, setSummary] = useState<VaultSummary | null>(null);
  const [records, setRecords] = useState<RecordListing[]>([]);

  const stateRef = useRef<VaultState | null>(null);
  const headerRef = useRef<VaultHeaderV1 | null>(null);
  const adapterRef = useRef<ReturnType<typeof createVaultAdapter> | null>(null);
  const deriveRef = useRef<DeriveFn | null>(options.derive ?? null);
  const idleRef = useRef<IdleMinutes>(DEFAULT_IDLE_MINUTES);
  const lastActivityRef = useRef(0);
  const mountedRef = useRef(true);

  const getDerive = useCallback((): DeriveFn => {
    if (deriveRef.current === null) deriveRef.current = createWorkerDeriver();
    return deriveRef.current;
  }, []);

  const refreshSummary = useCallback(
    async (state: VaultState) => {
      const adapter = adapterRef.current;
      if (adapter === null) return;
      const listed = await adapter.listRecords();
      if (!mountedRef.current) return;
      const kdf = state.header.kdf;
      setRecords(listed);
      setSummary({
        createdAt: state.header.createdAt,
        formatVersion: state.header.formatVersion,
        kdfSummary: `${kdf.algorithm}, ${kdf.memoryKiB} KiB, iterations=${kdf.iterations}, lanes=${kdf.parallelism}, ${kdf.hashLength} bytes`,
        recordCount: listed.length,
      });
    },
    [],
  );

  useEffect(() => {
    mountedRef.current = true;
    const initialIdle = readIdleMinutes();
    idleRef.current = initialIdle;
    void Promise.resolve().then(() => {
      if (mountedRef.current) setIdleMinutesState(initialIdle);
    });

    const adapter = createVaultAdapter(options.databaseName);
    adapterRef.current = adapter;
    let cancelled = false;

    void (async () => {
      try {
        const present = await adapter.hasHeader();
        if (cancelled) return;
        if (!present) {
          setStatus("empty");
          setNotice("No vault exists yet. You can create one.");
          return;
        }
        let header: VaultHeaderV1;
        try {
          header = await adapter.loadHeader();
        } catch {
          const stillPresent = await adapter.hasHeader();
          if (cancelled) return;
          setStatus(stillPresent ? "corrupt" : "empty");
          setNotice(
            stillPresent
              ? "An existing vault header could not be validated."
              : "No vault exists yet. You can create one.",
          );
          return;
        }
        headerRef.current = header;
        if (cancelled) return;
        setStatus("locked");
        setNotice("Your vault is locked.");
      } catch {
        if (cancelled) return;
        setStatus("unavailable");
        setNotice("Vault storage is unavailable in this browser.");
      }
    })();

    return () => {
      cancelled = true;
      mountedRef.current = false;
      adapterRef.current = null;
    };
  }, [options.databaseName]);

  const create = useCallback(
    async (phrase: string, confirmation: string) => {
      const problem = phraseProblem(phrase, confirmation);
      if (problem !== null) {
        setError(problem);
        return;
      }
      const adapter = adapterRef.current;
      if (adapter === null) {
        setError("Vault storage is unavailable in this browser.");
        return;
      }
      setBusy(true);
      setError(null);
      setNotice("Creating your vault…");
      let fresh: VaultState | null = null;
      try {
        try {
          const state = await createVault(phrase, getDerive());
          fresh = state;
          await adapter.saveHeader(state.header, { mode: "create" });
          // Persist succeeded: the live key belongs to a stored header and must
          // never be zeroized, even if reading the summary now fails.
          stateRef.current = state;
          headerRef.current = state.header;
          if (mountedRef.current) {
            setStatus("unlocked");
            setNotice("Vault created. It locks again when you leave.");
          }
          try {
            await refreshSummary(state);
          } catch {
            if (mountedRef.current) {
              setNotice("Vault created. The summary could not be read.");
            }
          }
        } catch {
          // Derivation or persistence failed: nothing was saved.
          if (fresh !== null) lockVault(fresh);
          if (mountedRef.current) {
            setError("The vault could not be created. Nothing was saved.");
            setNotice("");
          }
        }
      } finally {
        if (mountedRef.current) setBusy(false);
      }
    },
    [getDerive, refreshSummary],
  );

  const unlock = useCallback(
    async (phrase: string) => {
      if (phrase.length === 0) {
        setError("Enter a passphrase.");
        return;
      }
      const header = headerRef.current;
      const adapter = adapterRef.current;
      if (header === null || adapter === null) {
        setError("Vault storage is unavailable in this browser.");
        return;
      }
      setBusy(true);
      setError(null);
      setNotice("Unlocking your vault…");
      try {
        const state = await unlockVault(phrase, header, getDerive());
        stateRef.current = state;
        if (mountedRef.current) {
          setStatus("unlocked");
          setNotice("Vault unlocked.");
        }
        try {
          await refreshSummary(state);
        } catch {
          if (mountedRef.current) {
            setNotice("Vault unlocked. The summary could not be read.");
          }
        }
      } catch (reason) {
        if (mountedRef.current) {
          if (isVaultError(reason) && reason.code === "E_VAULT_FORMAT") {
            setStatus("corrupt");
            setError("The stored vault header could not be read.");
          } else if (
            isVaultError(reason) &&
            reason.code === "E_VAULT_BAD_PASSPHRASE"
          ) {
            setError("Incorrect passphrase.");
          } else {
            setError("The vault could not be unlocked.");
          }
          setNotice("");
        }
      } finally {
        if (mountedRef.current) setBusy(false);
      }
    },
    [getDerive, refreshSummary],
  );

  const lockNow = useCallback((reason: "manual" | "idle" | "pagehide" = "manual") => {
    const state = stateRef.current;
    if (state !== null) {
      lockVault(state);
      stateRef.current = null;
    }
    if (!mountedRef.current) return;
    setStatus((current) =>
      current === "unlocked" || current === "loading" ? "locked" : current,
    );
    setSummary(null);
    setRecords([]);
    setError(null);
    setNotice(
      reason === "idle"
        ? "Vault locked after inactivity."
        : reason === "pagehide"
          ? "Vault locked when the page was hidden."
          : "Vault locked.",
    );
  }, []);

  const changePhrase = useCallback(
    async (next: string, confirmation: string) => {
      const problem = phraseProblem(next, confirmation);
      if (problem !== null) {
        setError(problem);
        return;
      }
      const current = stateRef.current;
      const adapter = adapterRef.current;
      if (current === null || current.locked || adapter === null) {
        setError("Unlock the vault first.");
        return;
      }
      setBusy(true);
      setError(null);
      setNotice("Changing your passphrase…");
      try {
        try {
          const nextState = await changePassphrase(current, next, getDerive());
          await adapter.saveHeader(nextState.header, {
            mode: "rewrap",
            state: nextState,
          });
          // changePassphrase shares the live vaultKey buffer with `current`.
          // Never lock either state here; just drop the old reference.
          stateRef.current = nextState;
          headerRef.current = nextState.header;
          if (mountedRef.current) {
            setStatus("unlocked");
            setNotice("Passphrase changed. Your records are unchanged.");
          }
          try {
            await refreshSummary(nextState);
          } catch {
            if (mountedRef.current) {
              setNotice("Passphrase changed. The summary could not be read.");
            }
          }
        } catch {
          // The re-wrap was not persisted: the previous header stays current.
          // Do not zeroize nextState: it shares the live key with `current`.
          if (mountedRef.current) {
            setError("The passphrase could not be changed. The vault is unchanged.");
            setNotice("");
          }
        }
      } finally {
        if (mountedRef.current) setBusy(false);
      }
    },
    [getDerive, refreshSummary],
  );

  const setIdleMinutes = useCallback((value: IdleMinutes) => {
    if (!IDLE_PRESETS.includes(value)) return;
    idleRef.current = value;
    writeIdleMinutes(value);
    setIdleMinutesState(value);
    lastActivityRef.current = Date.now();
  }, []);

  const requireUnlocked = useCallback(() => {
    const current = stateRef.current;
    const adapter = adapterRef.current;
    if (current === null || current.locked || adapter === null) {
      throw new VaultError("E_VAULT_INVALID_INPUT");
    }
    return { current, adapter };
  }, []);

  const addRecord = useCallback(
    async (type: RecordType, content: string) => {
      if (content.length === 0) {
        setError("Enter record content.");
        return;
      }
      setBusy(true);
      setError(null);
      try {
        const { current, adapter } = requireUnlocked();
        await adapter.putRecord(current, type, content);
        await refreshSummary(current);
        if (mountedRef.current) setNotice("Encrypted record added.");
      } catch {
        if (mountedRef.current) {
          setError("The record could not be added.");
          setNotice("");
        }
      } finally {
        if (mountedRef.current) setBusy(false);
      }
    },
    [requireUnlocked, refreshSummary],
  );

  const deleteRecord = useCallback(
    async (id: string) => {
      setBusy(true);
      setError(null);
      try {
        const { current, adapter } = requireUnlocked();
        await adapter.deleteRecord(id);
        await refreshSummary(current);
        if (mountedRef.current) setNotice("Encrypted record deleted.");
      } catch {
        if (mountedRef.current) {
          setError("The record could not be deleted.");
          setNotice("");
        }
      } finally {
        if (mountedRef.current) setBusy(false);
      }
    },
    [requireUnlocked, refreshSummary],
  );

  const prepareExport = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const { current, adapter } = requireUnlocked();
      const stored = await adapter.dumpRecords();
      const bundle = await createBundle(current.header, stored);
      if (mountedRef.current) setNotice("Encrypted bundle exported.");
      return { json: JSON.stringify(bundle), filename: BUNDLE_FILENAME };
    } catch {
      if (mountedRef.current) {
        setError("The bundle could not be exported.");
        setNotice("");
      }
      return null;
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }, [requireUnlocked]);

  const importBundle = useCallback(
    async (text: string, phrase: string, mode: "replace" | "merge") => {
      if (phrase.length === 0) {
        setError("Enter the bundle passphrase.");
        return;
      }
      setBusy(true);
      setError(null);
      setNotice("Validating encrypted bundle…");
      let bundleState: VaultState | null = null;
      let adopted = false;
      let stored = 0;
      try {
        const bundle = await loadBundle(text);
        bundleState = await unlockVault(phrase, bundle.vault.header, getDerive());
        // Decrypt every bundled record BEFORE any storage write. A header that
        // cannot decrypt its records is rejected with no writes at all.
        const plaintexts: Array<{ type: RecordType; value: string }> = [];
        for (const record of bundle.vault.records) {
          plaintexts.push({
            type: record.type,
            value: await decryptRecord(bundleState.vaultKey, record),
          });
        }
        const adapter = adapterRef.current;
        if (adapter === null) throw new VaultError("E_VAULT_INVALID_INPUT");

        if (mode === "replace") {
          // Snapshot the current identity before the explicit destructive
          // replace; on any failure nothing has been written yet.
          const previous = stateRef.current;
          await adapter.restoreVault(bundle.vault.header, bundle.vault.records);
          // The bundle key is a separate buffer, so the previous key can be zeroized.
          if (previous !== null && previous !== bundleState) lockVault(previous);
          stateRef.current = bundleState;
          headerRef.current = bundle.vault.header;
          adopted = true;
          if (mountedRef.current) {
            setStatus("unlocked");
            setNotice("Vault replaced from encrypted bundle.");
          }
          try {
            await refreshSummary(bundleState);
          } catch {
            if (mountedRef.current) {
              setNotice("Vault replaced. The summary could not be read.");
            }
          }
        } else {
          const current = stateRef.current;
          if (current === null || current.locked) {
            throw new VaultError("E_VAULT_INVALID_INPUT");
          }
          for (const item of plaintexts) {
            await adapter.putRecord(current, item.type, item.value);
            stored += 1;
          }
          await refreshSummary(current);
          if (mountedRef.current) {
            setNotice(`Imported ${stored} encrypted record(s).`);
          }
        }
      } catch {
        if (mountedRef.current) {
          setError(
            stored > 0
              ? `Import stopped after ${stored} record(s) were added.`
              : "The bundle could not be imported. Your vault is unchanged.",
          );
          setNotice("");
        }
      } finally {
        if (bundleState !== null && !adopted) lockVault(bundleState);
        if (mountedRef.current) setBusy(false);
      }
    },
    [getDerive, refreshSummary],
  );

  const deleteVault = useCallback(async () => {
    const adapter = adapterRef.current;
    if (adapter === null) {
      setError("Vault storage is unavailable in this browser.");
      return;
    }
    const current = stateRef.current;
    setBusy(true);
    setError(null);
    try {
      if (current !== null) lockVault(current);
      await adapter.deleteVault();
      // A Dexie instance cannot be reused after db.delete(); give the now-empty
      // session a fresh adapter so a subsequent import/create works.
      adapterRef.current = createVaultAdapter(options.databaseName);
      stateRef.current = null;
      headerRef.current = null;
      setSummary(null);
      setRecords([]);
      if (mountedRef.current) {
        setStatus("empty");
        setNotice("Vault deleted.");
      }
    } catch {
      if (mountedRef.current) {
        setStatus("locked");
        setError("The vault could not be deleted.");
        setNotice("");
      }
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  }, [options.databaseName]);

  useEffect(() => {
    if (status !== "unlocked") return;
    const timeoutMs = idleMinutes * 60_000;
    lastActivityRef.current = Date.now();
    let timer: ReturnType<typeof setTimeout>;
    const schedule = () => {
      clearTimeout(timer);
      timer = setTimeout(() => lockNow("idle"), timeoutMs);
    };
    const onActivity = () => {
      lastActivityRef.current = Date.now();
      schedule();
    };
    const onVisibility = () => {
      if (
        document.visibilityState === "visible" &&
        Date.now() - lastActivityRef.current >= timeoutMs
      ) {
        lockNow("idle");
      }
    };
    const onHide = () => lockNow("pagehide");
    schedule();
    document.addEventListener("pointerdown", onActivity);
    document.addEventListener("keydown", onActivity);
    document.addEventListener("focusin", onActivity);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", onHide);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("pointerdown", onActivity);
      document.removeEventListener("keydown", onActivity);
      document.removeEventListener("focusin", onActivity);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", onHide);
    };
  }, [status, idleMinutes, lockNow]);

  return {
    status,
    error,
    notice,
    busy,
    idleMinutes,
    summary,
    records,
    create,
    unlock,
    lockNow,
    changePhrase,
    setIdleMinutes,
    addRecord,
    deleteRecord,
    prepareExport,
    importBundle,
    deleteVault,
  };
}
