# T-043 — Vault encrypted import/export and deletion

**Status:** `READY`
**Type:** Web feature (client-only UI + encrypted bundle format) + tests
**Dependencies:** T-0411 (`VERIFIED`), T-042 (`VERIFIED` 2026-12-16, including T-0421 `VERIFIED` and
T-005B `VERIFIED`). Current verified tree: HEAD `59de1e8` plus the verified working-tree changes from
T-005B/RV-063 and Manager gate notes (read `git status` and `NOTES.md` before editing).
**Requirements:** FR-VAULT-005, FR-VAULT-006; plus FR-VAULT-001, FR-VAULT-003, FR-VAULT-008,
FR-VAULT-009, FR-VAULT-010, NFR-SEC-013, NFR-A11Y-001–003
**Source documents:** `SPEC.md` FR-VAULT-* rows, `PRIVACY.md` §5 (format, rules), §7.2 (vault deletion),
§11 item 3 (verbatim copy), `ARCHITECTURE.md` §13 and §15.2, `EVALS.md` §2.1, `DECISIONS.md` D-010/OQ-005,
`NOTES.md` T-043 and its **Required carry**, `REVIEW.md` §8.6, `reports/reviews/RV-061.md` (`RV61-BLK-001`
context), `reports/reviews/RV-062.md` (T-0421 corrections and invariants to preserve).
**Evaluation gate:** Component + workflow + adversarial/at-rest unit evaluations (Vitest, fake IndexedDB,
fast injected KDF), **real-Chromium browser E2E** (Playwright) for every new flow with ten consecutive
green runs, regression against all existing baselines, and a surfaced 100-record bundle size/time
measurement. AI end-to-end and model evaluation are **N/A** (no model involved).

---

## 1. Read before editing

1. `AGENTS.md` — §3.1 (scope), §3.2 (privacy), §3.3 (security), §3.8 (tests, no weakened assertions or
   retries), §3.9, §5, §6, §7.
2. This prompt in full, then `SPEC.md` FR-VAULT-001…010, `PRIVACY.md` §5, §7.2, §11, `ARCHITECTURE.md`
   §13/§15.2, `EVALS.md` §2.1, `NOTES.md` T-043 (including Required carry), `REVIEW.md` §8.6, and
   `reports/reviews/RV-061.md` / `RV-062.md`.
3. Code you build on (read-only unless listed in §4):
   - `apps/web/src/features/vault/{adapter.ts,schema.ts,session.ts,vault-manager.tsx,index.ts}` — current
     adapter, state machine, UI, and tests (`session.test.tsx`, `session-errors.test.tsx`,
     `adapter.test.ts`, `boundary.test.ts`).
   - `packages/encryption/src/{vault.ts,records.ts,format.ts,errors.ts,kdf.ts,kdf-client.ts,index.ts}` —
     client-only vault cryptography (Argon2id KEK, AES-256-GCM wrap/records, validation helpers).
   - `apps/web/e2e/vault.spec.ts`, `apps/web/e2e/home.spec.ts`, `apps/web/playwright.config.ts`
     (`APPLYSMART_E2E_OUTPUT` per-run artifact dir, `retries: 0`, `trace`/`screenshot` on failure).
   - `apps/web/src/app/(vault)/vault/page.tsx` and `apps/web/src/components/app-shell.tsx` (page renders
     the client `VaultManager`; no route/nav change is expected).

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Verified foundations you must build on (do not re-implement)

**Crypto (`@applysmart/encryption`, client-only):**

```ts
createVault(phrase, derive = createWorkerDeriver(), params = DEFAULT_KDF_PARAMETERS): Promise<VaultState>
unlockVault(phrase, headerValue, derive?): Promise<VaultState>   // E_VAULT_BAD_PASSPHRASE / E_VAULT_FORMAT / E_VAULT_WEAK_KDF
changePassphrase(state, phrase, derive?): Promise<VaultState>   // same vault key, new salt/wrapped key
lock(state): void                                               // best-effort zeroize + state.locked = true
encryptRecord(vaultKey, type, plaintext, id?): Promise<VaultRecordV1>
decryptRecord(vaultKey, record, expectedType?): Promise<string> // E_VAULT_TAMPERED / E_VAULT_FORMAT
validateHeader(value): VaultHeaderV1        // rejects weak/malformed KDF and bad shapes
validateRecord(value): VaultRecordV1
RECORD_TYPES = ["profile","resume","answer","job_description","application","preference"]
// VaultHeaderV1 = { formatVersion: 1, kdf, wrappedKey: { nonce, ciphertext }, createdAt, label? }
// VaultRecordV1 = { id, type, version: 1, nonce, ciphertext, createdAt, updatedAt }
// Codes: E_VAULT_FORMAT | E_VAULT_WEAK_KDF | E_VAULT_BAD_PASSPHRASE | E_VAULT_TAMPERED |
//        E_VAULT_KDF_FAILED | E_VAULT_INVALID_INPUT
```

**Storage (`apps/web/src/features/vault/adapter.ts`):**

```ts
createVaultAdapter(databaseName?) => {
  saveHeader(value, { mode: "create" } | { mode: "rewrap", state } | { mode: "replace" }): Promise<VaultHeaderV1>
  loadHeader(): Promise<VaultHeaderV1>; hasHeader(): Promise<boolean>
  putRecord(state, type, plaintext, id?): Promise<VaultRecordV1>; getRecord(state, id): Promise<string>
  listRecords(type?): Promise<RecordListing[]>   // metadata only: id, type, createdAt, updatedAt
  updateRecord(state, id, plaintext); deleteRecord(id): Promise<void>
  clearVault(): Promise<void>; deleteVault(): Promise<void>; close(): void
}
```

- `saveHeader` modes (T-0411): `create` refuses when a header or records already exist; `rewrap`
  verifies the same vault key by decrypting one stored record before writing; `replace` clears both
  stores and writes the header in **one Dexie `rw` transaction** (WebCrypto must stay outside any Dexie
  transaction). **Do not remove or weaken these explicit modes or their tests.**
- The adapter currently has no method returning raw stored records (ciphertext) for a bundle export, and
  no atomic "replace header + insert records" path. You may add explicit, typed adapter methods inside
  §4's allowed paths (for example a validated raw-records dump for export and an explicit full-restore
  method), keeping the T-0411 modes intact and adding unit tests. No Dexie schema version bump or new
  store is needed or authorized; if you believe one is required, stop.
- T-0421 invariants to preserve: every passphrase/confirmation/plaintext input field clears on any
  `unlocked -> locked` transition (manual, idle, pagehide); persist and summary phases report failures
  honestly; `changePassphrase` never locks either state (shared key buffer); error notices are
  value-free. T-043 adds new phrase/plaintext inputs (import passphrase, record content) — they are
  covered by the same clearing rule.
- **Required carry (binding, from `NOTES.md` T-043):** import replace/merge must preserve the T-0411
  no-orphan invariant: snapshot the current vault identity before importing, use explicit `replace`
  (clear both stores + write the new header in one transaction) only after confirmed user intent, and
  reject imports whose header cannot decrypt at least one bundled record rather than writing a
  mismatched header over existing records. Merging must re-encrypt under the current vault key and never
  store records it cannot decrypt.

---

## 3. Objective

Ship encrypted, versioned vault bundle export/import (merge and replace) and irreversible, confirmed
deletion of individual records and of the whole vault on `/vault` — client-only, accessible, with honest
errors and no plaintext, key material, or network exposure. The vault stays strictly opt-in (FR-VAULT-001/
010); nothing is written to it automatically.

---

## 4. Scope and allowed files

```text
apps/web/src/features/vault/**            # adapter additions, session, bundle helpers, UI, unit tests
packages/encryption/**                    # only if a new validation/checksum/format helper belongs there; keep client-only + tests
apps/web/src/app/(vault)/**               # only if the vault page needs a change (likely none)
apps/web/e2e/**                           # vault spec + helpers (real Chromium)
reports/implementation/T-043.md           # report
```

**Nothing else.** No `apps/web/package.json`, no `pnpm-lock.yaml`, no new dependency, no `scripts/**`,
no `.github/**`, no `services/**`, no `apps/web/src/server/**` or tRPC/route handlers, no
`apps/web/Dockerfile*` or Compose changes, no `apps/web/src/components/app-shell.tsx`, no planning
documents (`NOTES.md`, `REVIEW.md`, `DECISIONS.md`, `SPEC.md`, `ARCHITECTURE.md`, `PRIVACY.md`,
`THREAT_MODEL.md`, `EVALS.md`), no Git write.

**Out of scope:** tool-specific record editors and prefill/save integration (T-044), plaintext export,
server sync, recovery key, CORS/CSP changes (T-045), passphrase strength meters, biometric/WebAuthn,
multi-tab coordination (single-tab assumption remains documented), changes to the T-0411 `saveHeader`
semantics, authentication algorithms beyond the existing WebCrypto primitives (`hash-wasm` Argon2id,
AES-256-GCM, HKDF, SHA-256). Do not implement custom cryptography.

**Minimal record surface (needed to make deletion and bundles usable in T-043):** in the `unlocked`
view, list stored records from **metadata only** (`listRecords`), allow adding a record via a labelled
type select (`RECORD_TYPES`) + labelled text content field (encrypted immediately with
`putRecord(state, type, content)`; plaintext lives only in transient component state and is cleared
after add and on lock), and delete a record only through a two-step confirmation. Do not display stored
record plaintext in the list; T-044 owns tool-specific editors and vault prefill.

---

## 5. Required design and behavior

### 5.1 Versioned encrypted bundle (FR-VAULT-006, ARCHITECTURE §13)

- Export produces a **JSON file** (UTF-8; e.g. `applysmart-vault-v1.json`), containing only:
  - `bundleVersion: 1` (explicit; unknown/missing versions rejected);
  - `exportedAt` (ISO timestamp, informational);
  - `vault: { header, records }` — the validated v1 header and the stored encrypted record envelopes
    (same format as IndexedDB; no re-encryption on export);
  - an integrity checksum: `SHA-256` over a **canonical serialization** of the bundle content
    (deterministic key ordering; document the exact canonical form) encoded as base64url/hex, e.g.
    `checksum: { algorithm: "SHA-256", digest }`. The checksum detects corruption/tampering; it is not a
    secret-key MAC — authenticity still comes from AES-GCM decryption on import.
- Export is available only while `unlocked`; it reads stored ciphertext through the adapter, builds the
  `Blob` client-side, triggers a download with `URL.createObjectURL` + an anchor `download` attribute, and
  revokes the object URL. No network request, no server route, no plaintext in the file, no phrase/key in
  the file, no record content in logs/URLs. Report the outcome in the live region (e.g. "Encrypted
  bundle exported.").
- Validation on import (all before any write, in this order at minimum): bounded file size and record
  count (choose explicit limits and enforce them; reject a >5 MiB file and >1000 records as a starting
  boundary), JSON parse guarded, exact/required field shapes, `bundleVersion === 1`, checksum
  algorithm/digest format and recomputed digest match, `validateHeader(bundle.vault.header)` (rejects
  weak/malformed KDF `E_VAULT_WEAK_KDF`/`E_VAULT_FORMAT`), every record passes `validateRecord`, record
  IDs are unique, header `formatVersion` matches record versions. Reject with safe, value-free errors and
  change nothing. Do not log file contents or error stacks.

### 5.2 Import: replace and merge

Both modes need an **import passphrase** field (labelled, autocomplete off, cleared on lock/success) for
the bundle's own header. Unlock the bundle header with `unlockVault(bundlePhrase, bundle.header)` and use
that state to decrypt **every** bundled record (a bundle whose header cannot decrypt any bundled record
is rejected before writing; zero-record bundles need only the valid header unlock). Lock/zeroize the
bundle state when done (it is a separate key buffer from the current vault state).

- **Replace** (importing the bundle as the whole vault): available both when the current vault is
  `empty` (new vault from bundle) and when it is `unlocked` (replacing the existing vault). For an
  existing vault: snapshot the current vault identity before importing; show an explicit confirmation
  that states the existing vault and all its records will be replaced and cannot be recovered; only after
  confirmation call the explicit `replace` path (clear both stores + write the new header in one Dexie
  transaction), then install all validated encrypted records. No `saveHeader(..., { mode: "create" })`
  over existing data and no partial header/record state. On success the session holds the imported
  unlocked state (the new header's key buffer), announces the import result, refreshes the summary/list,
  and locks/zeroizes the previous state only if it does not share the new key buffer. Cancel, wrong
  import phrase, weak/unsupported KDF, tampered checksum/ciphertext, malformed bundle, mismatched
  header/records, or any validation failure leaves the existing vault byte-for-byte unchanged (no
  writes, no orphan ciphertext, no replaced header) and reports a safe error.
- **Merge** (into the current vault): available only when the current vault is `unlocked`. Validate the
  bundle exactly as above, decrypt every bundled record with the bundle key, and re-encrypt each record's
  plaintext under the **current** vault key via `putRecord(currentState, record.type, plaintext)` (fresh
  IDs; never overwrite existing records) — never store records you cannot decrypt, never write a bundled
  header/records under the current vault. Perform all decryptions/validations before storing any record;
  if storing fails, report honestly and do not leave an unreadable record (records are self-validating
  encrypted envelopes). Zeroize the bundle state; the current vault and its key stay live/unlocked.
  Plaintext exists only transiently in memory and is never displayed/logged/stored.
- **Cancel** paths require no state change; while `locked`, no import/export/delete action is offered.

### 5.3 Deletion (FR-VAULT-005, PRIVACY §7.2)

- **Record deletion:** each stored record is listed from metadata only. A delete action opens an explicit
  in-page confirmation (not a single click) naming the record type (and ID or short label); `Cancel`
  keeps the record; confirming calls `adapter.deleteRecord(id)`, refreshes the list/count, announces
  the deletion, and does not read or display other plaintext. If deletion fails, report a safe error and
  do not claim success.
- **Whole-vault deletion:** unlocked-only. Show required warning copy that the vault and all records in
  this browser will be permanently deleted, cannot be undone, and that **encrypted exports are outside
  ApplySmart's control and must be deleted separately** (do not claim zero-knowledge or recoverability).
  Use an explicit two-step confirmation (e.g. reveal a confirmation panel with `aria-labelledby` /
  `aria-describedby`, focus moves to it, `Cancel` available). On confirm: zeroize in-memory keys
  (`lock` the live state), call `adapter.deleteVault()` to delete the IndexedDB database, clear all
  transient phrase/content state, transition the UI to the no-vault/create state (`empty`) with a live
  announcement such as "Vault deleted.", and ensure a reload shows the creation state. Cancel changes
  nothing. If deletion fails, do not claim the vault was deleted (surface a safe error; keep the session
  locked/honest) and do not leave a half-claimed state.
- Existing copy must remain verbatim: "The vault is encrypted in your browser. If you forget your
  passphrase, it cannot be recovered. Clearing browser data can delete the vault." and the opt-in copy
  ("The vault is optional. Tools work without it. Nothing is saved to it automatically.").

### 5.4 Security, privacy, and accessibility

- Client-only: no `@/server/**`, `next/headers`, `server-only`, `@trpc/*`, job features, cookies,
  headers, or server routes. No `fetch`/`XMLHttpRequest`/WebSocket/beacon calls for bundle or record
  operations. Export downloads and import file reads (`<input type="file">` + `File.text()`) stay local.
- Never write phrases, keys, or plaintext to `localStorage`, `sessionStorage`, cookies, IndexedDB,
  URLs, `console`, error messages, or the network. The only allowed persisted preference remains the
  validated numeric idle timeout. Bundle files contain ciphertext envelopes/header/checksum only.
- Bind all outputs as text (React escaping); no `dangerouslySetInnerHTML`; validate all bundle input at
  the boundary; enforce size/count limits; value-free user-safe errors (no stack traces, storage names,
  or crypto internals).
- Accessibility (NFR-A11Y-001–003): every new control (record type select, content input, add/delete
  buttons, import file input, import passphrase, merge/replace choice, confirm/cancel buttons) has a
  programmatic label; state changes and outcomes are announced via the existing `role="status"`
  `aria-live="polite"` region; errors use `role="alert"` and `aria-describedby`; confirmation panels
  move focus and are keyboard-operable in logical order with a visible focus ring and no colour-only
  signals; the existing skip link/heading structure stays intact.

---

## 6. Required tests

### 6.1 Component/workflow/adversarial (Vitest + `fake-indexeddb`, fast injected KDF)

Preserve all 166 existing web unit tests and add coverage for at least:

1. **Bundle format/export:** unlocked export produces a valid `bundleVersion: 1` JSON object with header,
   records, and SHA-256 checksum; canonical serialization is stable; a seeded synthetic sentinel record's
   plaintext and the phrase never appear in the bundle text; weak/malformed headers, wrong bundle
   version, non-JSON, oversized (>5 MiB), too many records (>1000), duplicate IDs, checksum mismatch,
   and tampered ciphertext are rejected with safe errors.
2. **Replace:** into an existing vault (existing header + seeded record) after confirmed intent installs
   the imported header/records atomically, old record gone, imported record decrypts with the imported
   phrase and new state usable, old key zeroized/not shared, no orphan; import into an empty vault
   works; cancel, wrong import phrase, weak KDF, mismatched header/records, checksum mismatch, and
   malformed bundle leave the existing header/records unchanged (assert exact before/after).
3. **Merge:** with an unlocked vault and existing record, importing a bundle adds the bundled record
   re-encrypted under the current vault key; both records decrypt after re-unlock; no bundled key/plain
   text persists; a mismatched/unreadable bundle is rejected with zero writes; wrong phrase/cancel leave
   the vault unchanged; bundle state is locked/zeroized and the current state stays live.
4. **T-0411 call-site invariant:** replace uses `saveHeader(..., { mode: "replace" })` only after
   confirmation and never `create` over existing data; merge never writes a header; failures produce no
   header/record orphaning (mirror the adapter's mode tests).
5. **Record list/add/delete:** metadata-only list; add encrypts and updates count; delete cancel keeps
   the record; confirm removes it from IndexedDB and the list; delete failure shows a safe error.
6. **Whole-vault deletion:** cancel keeps the vault and key; confirm deletes the IndexedDB database,
   zeroizes the in-memory state (`vaultKey.length === 0`, `locked === true`), clears fields, shows the
   create state and announcement, and a reload/remount still shows the create state; failure reports
   honestly without claiming deletion; no automatic recreation.
7. **Lock clearing (T-0421 regression):** idle/manual/pagehide lock clears existing phrase fields **and**
   the import passphrase **and** the record content input; announcement preserved; unlocked content
   fields never clear while typing.
8. **Preference/storage/privacy:** only the numeric idle key is ever written to web storage; no phrase,
   key, or sentinel plaintext in `localStorage`/`sessionStorage`/IndexedDB/web URLs; no network calls
   (spy on `fetch`/`XMLHttpRequest`); boundary tests assert no server/tRPC/job imports and no browser
   globals at module import.
9. **A11y:** labels resolve for every new control, live region text on export/import/delete, `role="alert"`
   errors, confirmation panel focus/labels, keyboard operability, pending/disabled states.

### 6.2 Browser E2E (real Chromium, `apps/web/e2e/vault.spec.ts` + existing specs)

Use synthetic constants only (e.g. `SYNTHETIC_PHRASE_A/B/C`, record sentinels like
`SYNTHETIC_RECORD_A`) and per-run artifact dirs outside the repository (`APPLYSMART_E2E_OUTPUT`). Keep
every existing 21 tests' coverage; replace the T-042-only assertion that no destructive control exists
with confirmation-gated destructive-flow tests (destructive controls must require confirmation and never
act on a single unconfirmed click). Cover at least:

1. Create → add synthetic record(s) → metadata shown and plaintext absent from the DOM list.
2. Export: download event produces a file; parse it and assert versioned bundle with header/records/
   checksum and **no** phrase/sentinel plaintext; assert same-origin-only requests (no export network).
3. Delete record: first click does not delete; cancel keeps the record and count; confirm removes it;
   reload shows it still gone.
4. Delete vault: cancel keeps the vault and unlock works; confirm returns to the create state, shows
   the live announcement, a reload still shows creating offered, and the `applysmart-vault` database is
   gone (or has no header/records); no sentinel plaintext remains in web storage/IndexedDB.
5. Replace import: export a bundle with record(s), delete the vault, import the bundle with its phrase
   (confirmed) → unlocked with the original record count/list restored; wrong import phrase / tampered
   checksum / weak-KDF bundle / mismatched header-record bundle show a safe alert and leave the vault
   unchanged.
6. Merge import: create a different vault with its own record and phrase, import the exported bundle
   with merge → both records listed, reload + unlock with the second phrase shows both, exported merge
   bundle contains no plaintext; cancel leaves the vault unchanged.
7. Lock/privacy regression: existing idle auto-lock, wrong/right phrase, manual lock, passphrase change,
   reload-locked, no-phrase-in-storage/URL/network and header-only IndexedDB assertions still pass; new
   import-phrase/record-content fields clear on lock.
8. Accessibility checks in the browser: new controls reachable by keyboard with accessible names; live
   region/alert roles verified.

Run the E2E suite **10 consecutive times**, all green, with per-run `APPLYSMART_E2E_OUTPUT` directories
outside the repository. No retries, no `waitForTimeout`-driven assertions, no skipped/deleted cases.

---

## 7. Commands and baselines (run sequentially; never concurrently)

```powershell
# 1. Web unit suite — five consecutive green runs (new timer/lock tests included)
pnpm --filter @applysmart/web test        # x5
pnpm --filter @applysmart/web typecheck   # exit 0
pnpm --filter @applysmart/web lint        # exit 0, 0 problems

# 2. Browser E2E — ten consecutive runs with per-run artifact dirs outside the repo
for ($i = 1; $i -le 10; $i++) {
  $env:APPLYSMART_E2E_OUTPUT = "$env:TEMP\opencode\t043-run-$i"
  pnpm --filter @applysmart/web test:e2e
}

# 3. Final build AFTER the E2E batch to restore apps/web/next-env.d.ts (MG-060-001)
pnpm --filter @applysmart/web build       # exit 0; routes must include /vault

# 4. Package and repository gates
pnpm --filter @applysmart/encryption typecheck
pnpm --filter @applysmart/encryption test                 # >= 6 files / 54 tests, all green
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1
$new = @(git ls-files --others --exclude-standard | ForEach-Object { (Resolve-Path $_).Path })
& powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1 @new
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/tests.ps1        # 54/54
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline
```

Baselines that must hold: web unit **166 existing tests all passing plus the new ones** (24 files today),
five consecutive green runs; web typecheck/lint exit 0; browser E2E **21 existing tests** (minus the
replaced T-042-only no-destructive assertion, with all its intent covered by the new confirmation tests)
plus new tests, ten consecutive green runs; web build exit 0 with `○ /vault`; encryption typecheck exit 0
and **≥ 54 tests**; contracts up to date; `STRUCTURE OK`; tree and explicit untracked secret scans `OK`;
CI fixture suite **54/54**; offline subset exit 0 with `secrets=pass`; no lockfile/manifest change; no
new dependency; no secret-scan allowlist or pattern change; `next-env.d.ts` back to committed content
after the final `next build`. Avoid scanner-shaped identifiers (`(api_key|secret|token|password)` followed
by `:`/`=` and 16+ token characters) — name variables `phrase`, never `password = "…"`, and keep the
report free of value-like strings.

---

## 8. Privacy and security requirements (non-negotiable)

- Client-only. No server route, tRPC procedure, cookie, header, or log may carry the phrase, key material,
  plaintext, header, bundle, or ciphertext. No analytics, telemetry, or third-party script.
- Keys and plaintext live only in memory; `lock()` is called on manual lock, idle expiry, best-effort
  page hide, and vault deletion; zeroization is best effort and described honestly.
- IndexedDB holds only the validated header and encrypted envelopes (T-041/T-0411 contract). Never store
  a passphrase hint, recovery data, bundle plaintext, or unencrypted metadata beyond the numeric idle
  timeout preference and the existing metadata-only record listing.
- Exported bundle contains ciphertext/header/checksum only; the user controls the downloaded file.
  Imported bundle files are untrusted input: validate at the boundary, enforce size/count limits, never
  evaluate/log contents, never trust checksum presence without recomputing, never trust KDF parameters
  (reject weak/malformed via `validateHeader`), never write before full validation.
- No silent writes: the vault is opt-in and adding records, importing, exporting, or deleting is always
  user-initiated. FR-VAULT-010.
- Never claim zero-knowledge; never imply the server or ApplySmart can recover a lost phrase or delete
  the user's exported files.
- Error messages are value-free and user-safe; no stack traces, storage names, or crypto internals.
- Bind all outputs as text (React escaping); no `dangerouslySetInnerHTML`.
- Synthetic fixtures only; no real personal data in tests, screenshots, bundle fixtures, or the report.

---

## 9. Performance and evaluation gate

- Measure bundle export/import size and time for **100 synthetic records** (note the seed plaintext size,
  bundle byte size, export time, import/validate time, and environment; report median/min/max over at
  least 3 runs). Informational; no pass/fail threshold is created by this task.
- Report `next build` route output including `/vault` and the total E2E duration; keep the existing KDF
  timing test unchanged. Browser-isolated Worker KDF timing stays `NOT RUN` unless actually measured
  (do not invent numbers).
- Evaluation gate for T-043: component (unit matrix §6.1) PASS; workflow (create → add record → export →
  delete record → delete vault → replace import → merge import → reload/unlock) PASS; browser E2E (§6.2)
  PASS in real Chromium 10 consecutive runs; adversarial/at-rest (tampered/malformed/oversize/weak-KDF/
  mismatched bundles rejected with no writes; no phrase or plaintext in storage/network/bundle/URL/logs;
  destructive actions confirmation-gated; key zeroization) PASS; regression (all baselines §7) PASS;
  performance bundle measurement reported; AI E2E N/A; ablation N/A. Any item that cannot run is
  `NOT RUN` with the reason — never substitute a mock or a single lucky run.

---

## 10. Environment constraints

- Windows host, PowerShell 5.1-compatible commands (PowerShell 7 unavailable); host Node v24 (pinned
  Node 22 remains unverified debt — record the actual version).
- No dependency install, registry pull beyond already-cached image layers, model download, or browser
  download. Playwright Chromium is already installed; `test:e2e` starts its own `next dev` on
  `127.0.0.1:3100`.
- Run the unit suite, the E2E suite, and the CI fixture suite sequentially; never run
  `scripts/ci.ps1 -Offline` at the same time as `scripts/ci/tests.ps1`.
- The AI service is container-only and untouched; no host Python.

---

## 11. Deployment and manual testing

This task changes the running web UI (and may change the bundled encryption source), so a local
rebuild/redeploy of `web` **is required** after the code is green. The web image build context was fixed
by T-005B (verified); do not modify Compose, the Dockerfile, published ports, or volumes:

```powershell
docker compose config --quiet
docker compose ps
docker compose build web                  # exit 0; no registry pull beyond cached layers
docker compose up -d web                  # web only; do not rebuild unrelated services
docker compose ps                         # web healthy; restart counts 0; only 127.0.0.1:3000 published
Invoke-WebRequest -Uri http://127.0.0.1:3000/health -UseBasicParsing
Invoke-WebRequest -Uri http://127.0.0.1:3000/vault -UseBasicParsing
```

Expected: `web`, `ai`, `redis` healthy; `/health` 200 `{"status":"ok",…}`; `/vault` 200. Leave the
rebuilt Mode A stack running for owner testing and report the exact commands, exit codes, container
states/restart counts, published ports, and route status so the Manager can give the owner manual test
steps. If a rebuild would need a registry pull or modify Compose/Dockerfile/ports, stop and report
instead.

---

## 12. Acceptance criteria

1. Export from an unlocked vault produces a versioned encrypted JSON bundle (header, ciphertext records,
   deterministic SHA-256 checksum) client-side with no phrase/plaintext/key material and no network
   request; wrong version, malformed, oversized, weak-KDF, mismatched, checksum-failed, or tampered
   bundles are rejected with safe value-free errors.
2. Replace import requires explicit confirmed intent, snapshots the existing vault, validates/decrypts
   every bundled record before writing, uses the explicit transactional `replace` path, installs all
   imported records, adopts the imported unlocked state, and never uses `create` over existing data; any
   cancel/validation failure leaves the existing vault unchanged with no orphan ciphertext.
3. Merge import requires an unlocked vault, decrypts all bundled records, re-encrypts each under the
   current vault key without overwriting existing records, never stores an unreadable record, and leaves
   the current vault/key live while zeroizing the bundle key.
4. Record listing is metadata-only; adding a record encrypts immediately; per-record delete and whole-
   vault delete each require explicit in-page confirmation; cancel preserves data; confirming record
   delete removes the ciphertext; confirming vault delete zeroizes memory, deletes the IndexedDB database,
   clears fields, returns to the create state with a live announcement, and survives reload; failure is
   reported honestly without claiming deletion; required irreversible/export warning copy is shown.
5. All existing lock/auto-lock/passphrase-change/reload behaviors still pass; every phrase/confirmation/
   record-content/import-phrase field clears on any `unlocked -> locked` transition; no phrase/key/
   plaintext appears in web storage, URLs, logs, IndexedDB, bundle, or network (asserted in unit and real
   browser tests).
6. Accessibility: labelled new controls, live-region announcements for export/import/delete outcomes,
   `role="alert"` errors, keyboard-operable confirmations with focus management and visible focus.
7. All §7 baselines pass with the exact commands listed; only §4 files changed; no new dependency,
   manifest, lockfile, schema/store, or server/tRPC change; tree and untracked secret scans clean; no Git
   write; deployment evidence shows a rebuilt healthy stack with `/vault` 200 and only loopback port
   3000.
8. `reports/implementation/T-043.md` is complete and honest (states, commands/exit codes, 5× unit and
   10× E2E run tables, 100-record bundle size/time with n and environment, deployment evidence,
   limitations, no `VERIFIED` claim).

---

## 13. STOP conditions

Stop and report (do not weaken a gate) if:

- a change appears necessary outside §4, or a new dependency/manifest/lockfile/Dexie schema-version
  change seems required;
- a bundle/import/delete path would need server code, a tRPC/contract change, or data outside the browser;
- a new cryptographic primitive or custom crypto implementation seems needed (use the existing reviewed
  WebCrypto + Argon2id composition only);
- the T-0411 `saveHeader` modes or their tests would need weakening, or import replace cannot be made
  no-orphan/atomic without breaking them;
- a test can only pass by loosening an assertion, skipping a case, adding a retry, or using a blind
  timeout driven by sleeps;
- real Chromium cannot launch, or the E2E server port 3100 conflicts with another process;
- the Docker rebuild needs a registry pull beyond cached layers or would modify Compose/Dockerfile/ports;
- a phrase, key, or real personal data is encountered (never print it);
- the suite fails after a correct fix (report the exact failure; do not rerun until green);
- the task cannot be finished honestly in one session.

---

## 14. Report format

Write `reports/implementation/T-043.md`:

```markdown
# Implementation Report — T-043

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## Bundle format
- bundleVersion, fields, canonical checksum serialization/algorithm, size/count limits, validation order

## Import modes and invariants
- replace: snapshot/confirm/transaction/state adoption/old-key zeroization; no-original-preserved on failure
- merge: re-encrypt under current key, all-or-nothing validation, bundle-key zeroization, no stores on failure
- T-0411 no-orphan call-site evidence (adapter tests + UI tests)

## Deletion
- record add/list (metadata only)/delete confirmation; whole-vault delete confirmation, key zeroization,
  IndexedDB database deletion, return to create state, failure handling, warning copy

## Files created or modified

## Commands run
- command — exact result/exit code
- five unit runs (file/test counts), ten E2E runs (exit/tests/duration/artifact dir), build route output

## Acceptance criteria
- [ ] AC-1 … AC-8 — evidence

## Test matrix
- unit matrix (§6.1) and browser matrix (§6.2)

## Evaluation gate
- component / workflow / browser E2E / adversarial-at-rest / regression results
- AI E2E: N/A; ablation: N/A
- 100-record bundle size/time (median/min/max, n, environment); KDF timing unchanged / NOT RUN details

## Privacy and security review
- what is stored where, what is never stored, at-rest/network/bundle evidence, residual risks

## Deployment evidence
- rebuild command, container states/restart counts/published ports, /health and /vault status codes

## Deviations

## Limitations, risks, and follow-ups
- single-tab assumption, best-effort zeroization, exported files outside ApplySmart control,
  tool-specific editors/prefill (T-044), Node 22/PS 7 debt, browser Worker KDF timing NOT RUN

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-043's independent review and the Manager gate follow; T-044 and all later tasks are not
authorized by this prompt.
