# T-041 — Vault storage adapter and record schema

**Status:** `READY`
**Type:** Vault / client-only storage
**Dependencies:** T-040 (`VERIFIED`), T-0401 (`VERIFIED`); both closed via RV-058 + Manager gate
**Decisions:** D-010 (vault architecture), PRIVACY.md §5 (ciphertext-only storage, `IndexedDB (Dexie.js)`),
ARCHITECTURE.md §15.2 (database `applysmart-vault`, stores `meta` and `records`, record envelope)
**Required carry (from `RV57-SUG-001`, required scope — not optional):** make `createVault` validate the
exact `KdfParameters` shape (the four strength fields) instead of spreading caller input and injecting
`algorithm: "argon2id"`, so a caller-supplied extra `algorithm` field (or any extra/missing key) is rejected
with `E_VAULT_FORMAT` rather than silently normalized; add the matching regression test. `validateHeader`,
`validateKdfParameters`, and existing `createVault` error codes/behaviour for valid calls must not change.
**Evaluation gate:** Component tests for the storage adapter against a real IndexedDB implementation in
tests (`fake-indexeddb`, no mocks of Dexie), the vault storage workflow test (create → unlock → put/get/
list/update/delete → lock), at-rest ciphertext-only inspection, corruption failures, migration/reopen,
static no-network/no-secret-logging checks, and a measured 100-record read/write benchmark. No model, GPU,
or AI evaluation applies; browser E2E is `NOT RUN` (no browser download authorized).

---

## 1. Read before editing

1. `AGENTS.md` §3.1, §3.2, §3.3, §3.4, §3.7, §3.8, §3.9, §6, §7, §9.
2. `PRIVACY.md` §5 (5.1 primitives table, 5.2 parameters, 5.3 vault format, storage rules) and §10
   deletion at rest.
3. `ARCHITECTURE.md` §15.2 (browser vault) and the boundary rules (`packages/encryption` is client-only,
   never imported by server code; `apps/web/src/server/**` never imports it).
4. `SPEC.md` FR-VAULT-004/006, FR-VAULT-009, NFR-SEC-013, NFR-COMP-001 (IndexedDB assumption).
5. `DECISIONS.md` D-010, D-025, D-026; `NOTES.md` T-041/T-042/T-043/T-044; `REVIEW.md` vault items.
6. Existing conventions: `apps/web/package.json`, `apps/web/vitest.config.mts`, `apps/web/vitest.setup.ts`,
   `apps/web/tsconfig.json`, `apps/web/next.config.ts`, `apps/web/eslint.config.mjs`,
   `apps/web/src/features/intake/**` (feature/test style), `packages/encryption/README.md`,
   `packages/encryption/src/{index,vault,format,records,errors}.ts`,
   `packages/encryption/tests/{boundary,kdf-validation,vault}.test.ts`.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Build the client-only vault storage adapter under `apps/web/src/features/vault/` that persists encrypted
vault data in IndexedDB (`applysmart-vault`) without holding key material, plus the `RV57-SUG-001` fix in
`@applysmart/encryption`:

- Dexie schema version 1 with two stores exactly as ARCHITECTURE.md §15.2:
  - `meta`: the validated vault header (`VaultHeaderV1`), single current vault record.
  - `records`: the encrypted record envelope `{id, type, version, nonce, ciphertext, createdAt, updatedAt}`
    keyed by `id` (UUID v4), with at most secondary indexes needed for list/filter (`type`, `updatedAt`).
    Do not persist plaintext, plaintext labels, plaintext titles, passphrases, KEKs, vault keys, record
    keys, or any plaintext-derived field. `id` and `type` remain clear because per-record key derivation
    and AAD require them (ARCHITECTURE §15.2 allows exactly that).
- Adapter API (names may vary, keep it small and typed) covering: store/read/validate the header
  (`saveHeader`, `loadHeader`), create/encrypt-and-put a record, read-and-decrypt a record, list encrypted
  records (optionally by `type`) for the UI without decrypting, update an existing record with a fresh
  nonce keeping `id`/`Type`/`createdAt`, delete one record, delete all vault data (`clearVault` removing
  the database or both stores), and delete the database for "delete entire vault".
- Every write boundary validates: header via the package validator, record envelope via the package
  validator before storing; every read validates before returning and fails with stable value-free
  `VaultError` codes, never plaintext or partial data.
- Operations that need keys take the current in-memory `VaultState`/`Uint8Array` vault key as an argument;
  the adapter must never cache keys between calls and must reject a locked state (`state.locked` or zeroed
  key) with `E_VAULT_INVALID_INPUT` before touching IndexedDB.
- Lock integration: `lock(state)` (package) clears the key; the adapter stores no key material and must
  fail closed after lock. No auto-lock timer or UI here (T-042).
- Export `validateHeader` and `validateRecord` (and any other existing validator strictly needed) from
  `@applysmart/encryption`'s public index so the adapter reuses them — no duplicated format logic and no
  new format rules. This is a re-export only; no change to validation behaviour.
- Complete the `RV57-SUG-001` correction in `createVault` (`packages/encryption/src/vault.ts` and the
  smallest helper change in `format.ts` if needed): validate the exact `KdfParameters` shape without
  injecting/overwriting an `algorithm` key in the caller's spread. A caller passing an object with an
  extra `algorithm` key, a missing key, or an unknown key must be rejected with `E_VAULT_FORMAT` before
  randomness/derivation (derive-spy proves zero derivations). Valid `DEFAULT_KDF_PARAMETERS` and the
  minimum boundary (`memoryKiB: 19456`, `iterations: 2`, `parallelism: 1`, `hashLength: 32`) still
  succeed and produce headers accepted by `validateHeader`. Keep `validateHeader`/`validateKdfParameters`
  behaviour and existing tests unchanged.

---

## 3. Dependencies (explicitly authorized in this prompt)

- Add `"@applysmart/encryption": "workspace:*"` to `apps/web/package.json` dependencies (local workspace
  package, no network).
- Install **only** these two packages into `@applysmart/web`, exact-pinned:
  - `dexie` (runtime dependency) — the library already named in `PRIVACY.md` §5.1 for IndexedDB storage.
  - `fake-indexeddb` (dev dependency, test-only) — real in-memory IndexedDB for tests; never imported by
    application code.
- **Network is authorized only to `https://registry.npmjs.org`** for those installs
  (`pnpm add --filter @applysmart/web --save-exact dexie@<exact>` and
  `pnpm add --filter @applysmart/web -D --save-exact fake-indexeddb@<exact>`). No other registry or host.
- Record in the report: name, exact version, license, runtime/bundle form, transitive dependencies
  added, and whether any install/postinstall script exists (reject a candidate with an opaque or
  unreviewable install script and STOP — do not substitute a different library, do not hand-write
  IndexedDB or Dexie, do not edit the lockfile by hand).
- Keep the lockfile delta limited to these additions, the workspace link, and pnpm's own normalization;
  do not change any other package version.

---

## 4. Required behaviour details

### 4.1 Schema and migration

- Database name: `applysmart-vault` (ARCHITECTURE.md §15.2). Export a constant for the name and keep it
  configurable only through the adapter factory parameter for tests (tests use unique names to isolate).
- Dexie schema version 1 declaring `meta` and `records` with their primary keys and indexes.
- Reopening an existing database preserves stored header/records byte-for-byte; a newer schema version
  path (upgrade) must leave encrypted records untouched. Cover reopen/upgrade behaviour with a test that
  seeds data, closes the database, reopens it, and verifies the unchanged data; if you include a
  test-only version-bump simulation to prove the upgrade callback preserves ciphertext, isolate it to a
  separate test database name and say so in the report.
- Do not declare indexes on ciphertext or any value that would require decryption.

### 4.2 Adapter rules

- The adapter must be usable in a browser and testable under Vitest; no top-level access to `window`,
  `document`, or `indexedDB` at module import time (open the DB lazily or through a factory/function).
- No `localStorage`/`sessionStorage`, no network APIs (`fetch`, `XMLHttpRequest`, `WebSocket`,
  `sendBeacon`, `EventSource`), no `console.`, no `process.env`, no telemetry, no `eval`/`new Function`,
  no server imports, no `@applysmart/encryption` import from `apps/web/src/server/**` or `apps/web/src/app/api/**`.
- Errors are `VaultError` instances with the existing stable codes (`E_VAULT_FORMAT` for malformed input/
  payload, `E_VAULT_TAMPERED` for authentication failures on decrypt, `E_VAULT_INVALID_INPUT` for locked
  state/invalid arguments). IndexedDB-level failures must be wrapped into a value-free error code; never
  include record contents, keys, passphrases, or database dumps in messages, and never log them.
- Encrypt/decrypt through `@applysmart/encryption`'s existing functions (no re-implemented crypto, format,
  HKDF, or nonce logic). Updating a record calls the package encryption to get a fresh 12-byte nonce and
  preserves the existing `id` and `createdAt` while advancing `updatedAt` (if `encryptRecord` sets both
  timestamps, adjust the stored envelope's timestamps rather than duplicating crypto).
- "List" returns only the envelope fields needed to display metadata without decryption (`id`, `type`,
  `createdAt`, `updatedAt`) and never ciphertext-garbled plaintext; tests assert no plaintext marker
  appears in listed data.
- `clearVault`/delete must be irreversible for that database name and must not leave records in either
  store; a test reopens the database and asserts emptiness.
- If `apps/web/next.config.ts` needs `transpilePackages: ["@applysmart/encryption"]` (or equivalent) for
  the Next build to resolve the workspace TypeScript package, make only that minimal change and record it.
  Do not otherwise change next.config.ts security headers.

### 4.3 Test environment

- Tests live beside the feature as `apps/web/src/features/vault/**/*.test.ts` (matched by
  `apps/web/vitest.config.mts` `src/**/*.test.{ts,tsx}`), using `fake-indexeddb` (for example
  `fake-indexeddb/auto` per test file or an isolated setup inside test code) and the real Node WebCrypto.
- No mocking of Dexie/IndexedDB: use `fake-indexeddb` so queries, indexes, and transactions are real.
- If `jsdom` lacks `crypto.subtle`/`crypto.randomUUID`, set them in test setup from
  `node:crypto.webcrypto` (Node 22-compatible) rather than stubbing crypto. A minimal edit to
  `apps/web/vitest.setup.ts` is allowed only for that purpose; record it.
- All test data synthetic (`SYNTHETIC_…` passphrases/plaintext); no real data, keys, or network.

---

## 5. Required tests (Vitest, deterministic, synthetic data only)

1. **RV57-SUG-001 regression (in `packages/encryption/tests/`):** `createVault` rejects an input whose
   `algorithm` field is wrong/extra, an input with an unknown extra key, a missing key, and non-integer/
   weak values with `E_VAULT_FORMAT`/`E_VAULT_WEAK_KDF`; a derive spy proves zero derivations on every
   rejection; valid defaults and the minimum boundary still create a header accepted by `validateHeader`
   and unlock. Confirm existing 53 package tests still pass (54+ total).
2. **Adapter component tests:** header save/load validation round-trip; put/get record round-trip with
   decryption back to the original plaintext; update re-encrypts with a fresh nonce, keeps `id`/`type`/
   `createdAt`, changes `ciphertext` even for identical plaintext, and advances `updatedAt`; list returns
   metadata only; delete one record; delete all/clear database; locked state and invalid arguments reject
   before any DB write.
3. **At-rest ciphertext-only inspection:** open the underlying IndexedDB stores directly (or via
   `fake-indexeddb`) after writing records and assert stored values contain only the header/envelope
   fields; no plaintext marker string, passphrase, vault key, or record key appears anywhere in stored
   values; `meta` holds only the validated header. A negative fixture or marker proves the inspection can
   detect plaintext if it were present.
4. **Corruption/failure tests:** seed malformed record envelope (missing/invalid field, wrong type,
   non-UUID id, bad base64url, truncated tag/ciphertext, wrong version), corrupted header in `meta`, and
   a record whose ciphertext was mutated → stable value-free error (`E_VAULT_FORMAT`/`E_VAULT_TAMPERED`/
   `E_VAULT_WEAK_KDF` as appropriate), no plaintext returned, no crash/unhandled rejection.
5. **Workflow test:** createVault → saveHeader → put encrypted records of several types → list → get and
   decrypt → update one → changePassphrase (new header saved) → records still decrypt unchanged →
   lock(state) → adapter rejects further get/put/update with `E_VAULT_INVALID_INPUT` → clear/delete.
   Use the fast/synthetic test KDF parameters through the `derive` seam from T-040, not real 64 MiB runs
   in every test.
6. **Migration/reopen test:** close and reopen the database (and, if simulated, run an isolated upgrade)
   and verify header/records remain unchanged and decryptable.
7. **Static boundary/security checks (in web tests):** scan `apps/web/src/features/vault` source for
   forbidden network/logging/storage-alternative APIs (`fetch(`, `XMLHttpRequest`, `WebSocket`,
   `sendBeacon`, `EventSource`, `localStorage`, `sessionStorage`, `console.`, `process.env`,
   `eval(`, `new Function`); assert none exist; scan `apps/web/src/server`, `apps/web/src/app/api`,
   `services/ai/src`, `services/ai/evals` for imports of `@applysmart/encryption` or `features/vault`
   (with a negative fixture proving the scanner finds a seeded import); assert no `postinstall`/`install`
   scripts were added.
8. **Performance measurement (informational, not a pass/fail threshold):** in the Vitest environment with
   `fake-indexeddb`, measure writing then reading/listing 100 synthetic records; report count, median/mean
   milliseconds, environment (Node version, jsdom/fake-indexeddb versions), and note that browser
   IndexedDB timings remain `NOT RUN` (T-042/T-017). Do not change KDF/AES parameters or storage format
   for a number.
9. **Regression baselines:** web suite grows from **16 files / 107 tests** by the new tests (existing 107
   must still pass); encryption grows from **53 tests** (existing 53 still pass); lint/typecheck/build
   exit 0; `scripts/ci/tests.ps1` **54/54**; offline subset exit 0 with `secrets=pass`; contracts up to
   date; `STRUCTURE OK`. Do not add a secret-scan allowlist entry: avoid scanner-shaped identifiers
   (a `secret`/`token`/`password` identifier assigned a 16+ character token) in new source, tests, and
   the implementation report. Run an explicit-path secret scan on every new/untracked file before
   reporting (the tracked-tree scan skips untracked files until commit).

---

## 6. Evaluation gate

- **Component evaluation:** adapter unit tests + RV57-SUG-001 regression + format validation — all pass.
- **Workflow evaluation:** create → save header → put/get/list/update → change passphrase → lock →
  clear/delete — pass.
- **AI end-to-end evaluation:** N/A (no model, no AI workflow).
- **Browser E2E:** `NOT RUN` — no browser download authorized; unit/integration tests use real
  `fake-indexeddb` + real WebCrypto. Do not claim browser IndexedDB or real-device evidence.
- **Regression evaluation:** existing web 107 tests, encryption 53 tests, CI 54/54, offline subset,
  contracts, structure — green; no baseline weakened.
- **Adversarial/security evaluation:** ciphertext-only at-rest inspection, corruption cases, locked-state
  rejection, static network/logging/boundary scans (with negative fixture), explicit secret scan —
  pass; scanner detection not weakened.
- **Performance/cost:** measured 100-record write/read/list in `fake-indexeddb` (informational);
  browser performance `NOT RUN`; zero cloud cost.
- **Ablation:** N/A.

---

## 7. Security and privacy requirements

- Passphrase, KEK, vault key, record keys, and plaintext never reach IndexedDB, logs, errors, or the
  network; the adapter stores ciphertext/header only (FR-VAULT-009, NFR-SEC-013).
- No network APIs, telemetry, analytics, third-party scripts, or CDN fetch anywhere in the new code.
- Reuse `@applysmart/encryption` validation/encryption; no duplicated crypto/format logic; no custom
  crypto; no weakening KDF parameters.
- No plaintext labels/metadata beyond `id`/`type` and timestamps required by ARCHITECTURE §15.2.
- Value-free `VaultError` codes only; no raw IndexedDB error contents echoed to users/logs.
- No allowlist entry or scanner pattern change; synthetic test values only.

---

## 8. Numbered steps

1. `git status --short` (tree is clean at `f79afe4`; confirm no unexpected changes).
2. Read §1 documents and inspect the listed files.
3. Implement the `RV57-SUG-001` exact-shape validation in `packages/encryption` and its regression tests;
   confirm `createVault` still validates before derivation and existing tests pass.
4. Add the workspace dependency and install exact-pinned `dexie` + `fake-indexeddb` (registry-only);
   record versions/licenses/transitive deps.
5. Implement `apps/web/src/features/vault/` schema + adapter + validators re-export (minimal
   `apps/web/next.config.ts` `transpilePackages` only if the build requires it).
6. Write the tests in §5; add the 100-record measurement.
7. Run every command in §9 and capture exact output.
8. Run an explicit-path secret scan that includes every new/untracked file (source, tests, report,
   prompt if untracked) in addition to the tracked-tree scan.
9. Confirm only allowed files changed; no Git write.
10. Write `reports/implementation/T-041.md` in the §12 format.
11. Stop. Do not start T-042 or any later task.

---

## 9. Required commands and baselines

```powershell
pnpm --filter @applysmart/encryption typecheck
pnpm --filter @applysmart/encryption test
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web build
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1
# explicit scan including every new/untracked file:
$new = @(git ls-files --others --exclude-standard | ForEach-Object { (Resolve-Path $_).Path })
& powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1 @new
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/tests.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline
```

Baselines to preserve: encryption typecheck exit 0 and **53+ tests** (all existing 53 pass); tree secret
scan `OK`; explicit scan of untracked files `OK` with no findings; `tests.ps1` **54/54**; offline subset
exit 0 with all five selected steps `pass` (`secrets=pass`); web existing **107 tests** pass and
lint/typecheck/build exit 0; contracts `Contracts are up to date.`; `STRUCTURE OK`. AI service/evals are
untouched and not required here.

---

## 10. Environment constraints

- Windows host; PowerShell 5.1-compatible commands; Node 24 host (pinned Node 22 remains environment debt
  — record the actual Node version; do not claim Node 22 evidence).
- Python/AI service is container-only and not touched here.
- No model, GPU, Docker/Compose start, image pull, browser download, or dependency beyond
  `dexie` + `fake-indexeddb` (+ the local workspace link); network only to `https://registry.npmjs.org`
  for those two packages.
- Never read or print `.env*`; no real personal data or secrets.
- No commit, push, tag, reset, or other Git write.

---

## 11. Docker deployment and manual testing

- **Deployment required:** No. The adapter is not wired into any route or UI yet (T-042); no runtime,
  API, config, or Compose change. Do not rebuild or redeploy containers.
- **Manual testing:** None for the owner in this task; the vault has no user-facing entry point until
  T-042. State this in the report.
- Leave the existing Mode A stack untouched if it is running.

---

## 12. Acceptance criteria

1. `RV57-SUG-001` fixed: `createVault` validates the exact `KdfParameters` shape (no injected/normalized
   `algorithm`), rejects extra/missing/unknown fields with `E_VAULT_FORMAT` before any randomness or
   derivation (derive-spy test), and valid default/minimum parameters still create/unlock; existing
   validators unchanged.
2. Dexie schema v1 for `applysmart-vault` with `meta` (header) and `records` (encrypted envelope), exact
   fields per ARCHITECTURE §15.2, no plaintext/labels/keys stored.
3. Adapter CRUD works end-to-end with `@applysmart/encryption`: save/load header, encrypted put/get,
   update with fresh nonce preserving id/type/createdAt, list metadata, delete one, clear/delete all.
4. Locked/invalid state rejects before writing; corrupted header/record fails safely with stable
   value-free codes and no plaintext.
5. Reopen/migration preserves stored header/records unchanged.
6. Static checks pass: no network/logging/storage-alternative APIs in the new feature; no server imports
   of the encryption package or vault feature (negative fixture present); no install scripts.
7. `dexie` and `fake-indexeddb` exact-pinned, registry-only, recorded with version/license/transitive
   deps; workspace link added; lockfile delta limited.
8. 100-record measurement reported with environment and uncertainty note; browser timing `NOT RUN`;
   no unmeasured claim; no KDF/format change.
9. All §9 commands pass with the stated baselines; only allowed files changed; explicit untracked-file
   secret scan clean; no Git write.
10. `reports/implementation/T-041.md` is complete and honest (exact outputs, dependency provenance,
    test counts, `NOT RUN` items, limitations, no `VERIFIED` claim).

---

## 13. Allowed files

```text
apps/web/src/features/vault/**
apps/web/package.json
apps/web/next.config.ts            (only transpilePackages for @applysmart/encryption if required)
apps/web/vitest.setup.ts           (only WebCrypto availability in tests if required)
packages/encryption/**             (RV57-SUG-001 fix, validator re-exports, tests, README if API list changes)
pnpm-lock.yaml
reports/implementation/T-041.md
```

**Nothing else.** Do not edit planning documents (`NOTES.md`, `REVIEW.md`, `DECISIONS.md`, `SPEC.md`,
`ARCHITECTURE.md`, `PRIVACY.md`, `THREAT_MODEL.md`, `EVALS.md`), `scripts/**`, `.github/**`, `services/**`,
UI routes/components, `packages/contracts/**`, `apps/web/src/server/**`, or other apps/web source.

---

## 14. STOP conditions

Stop and report (do not guess or substitute) if:

- the registry is unreachable or neither `dexie`/`fake-indexeddb` can be installed exact-pinned with an
  acceptable license and no opaque install scripts — do not hand-write IndexedDB or substitute another
  library;
- `@applysmart/encryption` cannot be consumed from `apps/web` without changing other configuration,
  the toolchain, Node version, or unrelated packages;
- the existing encryption validators are insufficient for safe read validation and would require
  changing format/validation rules or crypto behaviour beyond the authorized `RV57-SUG-001` fix;
- a real secret, credential, or personal data is encountered (do not print it);
- an existing test or baseline would need weakening or deletion;
- a change outside the allowed paths seems necessary;
- the task cannot be completed honestly in one session.

---

## 15. Report format

Write `reports/implementation/T-041.md`:

```markdown
# Implementation Report — T-041

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## Dependencies added (T-041)
- name, exact version, license, why chosen, transitive deps, install scripts (none?)

## RV57-SUG-001 correction
- exact change and regression evidence

## Storage schema and adapter
- database/store/indexes, envelope shape, API surface, re-exported validators, error mapping

## Files created or modified

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...
- [ ] AC-10 — report honest

## Tests
- web — counts (new vs existing 107)
- encryption — counts (new vs existing 53)
- at-rest inspection, corruption, workflow, migration, static boundary — results
- secret scans (tree + explicit untracked paths) — results
- 100-record measurement — parameters, runs, median/mean ms, environment
- Regression — baselines
- Not run — reason (browser E2E, browser IndexedDB timing, etc.)

## Evaluation gate
- Component, workflow, adversarial/security, regression, performance/cost
- AI E2E: N/A; Browser E2E: NOT RUN with reason
- Ablation: N/A

## Privacy and security review
Data handled, what is stored in IndexedDB, what is never stored/logged/sent, error surfaces, residual risks.

## Deviations

## Limitations, risks, and follow-ups
No UI/auto-lock (T-042), no import/export (T-043), no tool integration (T-044); browser timing; Node 22 debt.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-042 and all later tasks are not authorized by this prompt.
