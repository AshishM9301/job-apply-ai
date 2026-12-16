# T-042 — Vault lifecycle UI and auto-lock

**Status:** `READY`
**Type:** Web feature (client-only UI) + tests
**Dependencies:** T-0411 and T-041 (`VERIFIED`), T-040/T-0401/T-0401A (`VERIFIED`)
**Dependency revision:** T-028 (shared tools shell) is **not** a dependency — see D-041. The vault UI is
client-only, has no job/progress/session surface, and lives in its own `(vault)` route group.
**Requirements:** FR-VAULT-001, FR-VAULT-002, FR-VAULT-003, FR-VAULT-005, FR-VAULT-008, FR-VAULT-010,
NFR-SEC-013, NFR-A11Y-001–003
**Source documents:** `SPEC.md` FR-VAULT-* rows, `PRIVACY.md` §5 (verbatim rules and copy), `ARCHITECTURE.md`
§15.2, `EVALS.md` §2.1, `DECISIONS.md` D-041, `REVIEW.md` §8.4 (T-041/T-0411 gate), `reports/reviews/RV-060.md`
**Evaluation gate:** component + workflow + adversarial/at-rest unit evaluations (Vitest, fake IndexedDB),
**real-Chromium browser E2E** (Playwright) for every lifecycle path, regression against all existing
baselines, and surfaced KDF timing. AI end-to-end and model evaluation are **N/A** (no model involved).

---

## 1. Read before editing

1. `AGENTS.md` — §3.1 (scope), §3.2 (privacy), §3.3 (security), §3.8 (tests), §3.9, §6, §7.
2. This prompt in full, then `PRIVACY.md` §5 (vault primitives, rules, required copy) and `ARCHITECTURE.md`
   §15.2.
3. `DECISIONS.md` D-041 (why T-028 is not a dependency), D-010/OQ-005 (vault scope).
4. `reports/reviews/RV-060.md` and `reports/implementation/T-0411.md` for the verified adapter contract.
5. Code you will build on (read-only unless listed in §4):
   - `apps/web/src/features/vault/{adapter.ts,schema.ts,index.ts}` — the storage adapter.
   - `packages/encryption/src/{vault.ts,kdf.ts,kdf-client.ts,records.ts,format.ts,errors.ts}`.
   - `apps/web/src/components/app-shell.tsx`, `apps/web/src/app/layout.tsx`,
     `apps/web/src/app/(tools)/intake/page.tsx`, `apps/web/e2e/{home,intake}.spec.ts`,
     `apps/web/playwright.config.ts`, `apps/web/vitest.config.mts`, `apps/web/vitest.setup.ts`.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Verified foundations you must build on (do not re-implement)

**Crypto (`@applysmart/encryption`, client-only):**

```ts
createVault(passphrase, derive = createWorkerDeriver(), params = DEFAULT_KDF_PARAMETERS): Promise<VaultState>
unlockVault(passphrase, headerValue, derive?): Promise<VaultState>   // throws E_VAULT_BAD_PASSPHRASE / E_VAULT_FORMAT
changePassphrase(state, passphrase, derive?): Promise<VaultState>    // same vault key, new salt/wrapped key
lock(state): void                                                   // best-effort zeroize + state.locked = true
isVaultError(error): error is VaultError
// VaultState = { header: VaultHeaderV1; vaultKey: Uint8Array; locked: boolean }
// DEFAULT_KDF_PARAMETERS = { memoryKiB: 65536, iterations: 3, parallelism: 1, hashLength: 32 }
// Codes: E_VAULT_FORMAT | E_VAULT_WEAK_KDF | E_VAULT_BAD_PASSPHRASE | E_VAULT_TAMPERED |
//        E_VAULT_KDF_FAILED | E_VAULT_INVALID_INPUT
```

**Storage (`apps/web/src/features/vault`):**

```ts
createVaultAdapter(databaseName?) => {
  saveHeader(value, options: SaveHeaderOptions): Promise<VaultHeaderV1>, // modes: create | rewrap | replace
  loadHeader(): Promise<VaultHeaderV1>,
  putRecord(state, type, plaintext, id?), getRecord(state, id), listRecords(type?),
  updateRecord(state, id, plaintext), deleteRecord(id), clearVault(), deleteVault(), close(),
}
```

`saveHeader` requires an explicit mode (T-0411):
- `{ mode: "create" }` — succeeds only when no header and no records exist; otherwise
  `E_VAULT_INVALID_INPUT` with no write.
- `{ mode: "rewrap", state }` — passphrase change only; verifies the same vault key by decrypting one
  stored record before writing; rejects a foreign/locked key without writing.
- `{ mode: "replace" }` — destructive; **reserved for T-043 import/deletion. Do not use it in T-042.**

**Tooling already proven in this repository:** real Chromium via Playwright 1.66.0 works
(`pnpm --filter @applysmart/web test:e2e` → 13/13 passing against `next dev` on `127.0.0.1:3100`).
`page.clock` is available for deterministic idle tests. No browser download is needed.

---

## 3. Objective

Ship the vault lifecycle UI at `/vault` (route group `(vault)`): first-time creation with explicit
warnings, unlock, manual lock, idle auto-lock (default **10 minutes**, `PRIVACY.md` §5), passphrase change
via same-key re-wrap, and safe error states — client-only, accessible, with no plaintext or key material
outside memory and no server/network transmission. The vault stays strictly opt-in (FR-VAULT-001/010):
tools never require it and nothing is written to it automatically.

---

## 4. Scope and allowed files

```text
apps/web/src/app/(vault)/**                 # route group: page/layout as needed
apps/web/src/features/vault/**              # session hook, UI components, helpers, tests
apps/web/src/components/app-shell.tsx       # add exactly one nav link to /vault
apps/web/src/components/app-shell.test.tsx  # only if it exists; otherwise create the test beside it
apps/web/e2e/vault.spec.ts                  # new browser spec
packages/ui/**                              # only if a genuinely shared primitive is needed (currently README only)
reports/implementation/T-042.md             # report
```

**Nothing else.** No `packages/encryption/**` changes, no `scripts/**`, no `.github/**`, no `services/**`,
no `apps/web/package.json`, no `pnpm-lock.yaml`, no Compose/Dockerfile changes, no planning documents
(`NOTES.md`, `REVIEW.md`, `SPEC.md`, `ARCHITECTURE.md`, `PRIVACY.md`, `THREAT_MODEL.md`, `EVALS.md`,
`DECISIONS.md`). No Git write.

**Out of scope:** record browsing/editing UI (T-043/T-044), export/import bundle (T-043), deletion of
records or the whole vault (T-043), vault prefill of tools (T-044), server routes, tRPC changes, contract
regeneration, recovery keys, passphrase strength meters beyond a length check, biometric/WebAuthn unlock.

---

## 5. Implementation steps

1. **Route group and page.** Create `apps/web/src/app/(vault)/vault/page.tsx` rendering a heading
   (level 1) and the vault feature component. The page must be safe to prerender: no `indexedDB`, `crypto`,
   `window`, or Dexie access at module scope or during render. All browser access happens in effects or
   event handlers. Keep the existing root `AppShell`; do not import tools-shell components, `@/server/**`,
   `next/headers`, `server-only`, job features, or `@trpc/*`.
2. **Session module.** Add a client-only module (for example `apps/web/src/features/vault/session.ts`)
   exposing a hook such as `useVaultSession()` with an explicit state machine:

   | State | Meaning |
   |---|---|
   | `loading` | initial read of the header has not finished |
   | `empty` | `loadHeader()` failed with "not found" semantics → first-time creation is offered |
   | `locked` | a valid header exists but no key is in memory |
   | `unlocked` | key in memory, header validated |
   | `corrupt` | a header exists but cannot be validated (never offer creation over it) |
   | `unavailable` | storage access failed (private mode, blocked IndexedDB) |

   Rules:
   - Distinguish "no header" from "unreadable header" honestly; the adapter throws `E_VAULT_FORMAT` for
     both, so inspect the underlying absence explicitly (for example a small `hasHeader()` helper using the
     adapter/Dexie or a catch that re-checks existence) — never offer creation when a header row exists.
   - `create(phrase)`: reject locally when the phrase is empty or longer than 1024 UTF-8 bytes (the package
     enforces the byte cap), call `createVault(phrase)` with the **default worker deriver and
     `DEFAULT_KDF_PARAMETERS`** in production, persist with `saveHeader(header, { mode: "create" })`, then
     hold the state in memory. If persistence rejects, discard the fresh key (`lock(state)`), surface a safe
     error, and do not claim the vault exists.
   - `unlock(phrase)`: `unlockVault(phrase, header)`; map `E_VAULT_BAD_PASSPHRASE` and `E_VAULT_FORMAT`
     distinctly; never echo the phrase or the derived bytes.
   - `lockNow()`: `lock(state)` then drop the reference on the next tick so the UI re-renders locked; clear
     the passphrase input fields.
   - `changePhrase(nextPhrase)`: `changePassphrase(state, nextPhrase)` then
     `saveHeader(newHeader, { mode: "rewrap", state: newState })`. **Do not call `lock(previousState)`** —
     `changePassphrase` returns a state that shares the same `vaultKey` buffer, so locking the previous
     state would zero the live key. Replace the state reference and let the old object be collected.
   - Provide a test seam: an optional `derive` injection (default `createWorkerDeriver()`), so unit tests can
     pass fast parameters. Production must never pass test parameters.
   - No key material, phrase, or plaintext may be written to `localStorage`, `sessionStorage`, cookies,
     IndexedDB, URLs, `console`, error messages, or the network. The only persisted preference allowed is
     the numeric idle timeout under a single fixed key (for example `applysmart.vault.idleMinutes`), and it
     must be validated against the allowlist before use.
3. **Auto-lock (FR-VAULT-003, `PRIVACY.md` §5).** Default idle timeout **10 minutes**, configurable through
   a labelled select with the presets `1`, `5`, `10` minutes. Track activity with `pointerdown`, `keydown`,
   and `focusin` listeners plus a single scheduled timeout; clear timers on unmount and on lock. Defend
   against throttled timers: on `visibilitychange` to visible, lock if elapsed time exceeds the timeout.
   Add a best-effort `pagehide` lock (memory-only keys already mean a reload is locked). Announce the lock
   transition (`role="status"`, `aria-live="polite"`) with copy such as "Vault locked after inactivity."
   Auto-lock must be deterministic under fake timers and under Playwright's `page.clock`.
4. **Required copy and warnings (FR-VAULT-008, `PRIVACY.md` §5.6 item 3).** Before the creation form is
   usable, show verbatim: "The vault is encrypted in your browser. If you forget your passphrase, it cannot
   be recovered. Clearing browser data can delete the vault." Also state that the vault is optional, that
   tools work without it, and that nothing is saved to it automatically (FR-VAULT-001/010).
5. **States and controls.**
   - `empty`: creation form (passphrase + confirmation, both labelled, autocomplete off), warning block,
     KDF/derivation progress state while creating (the deriver is a Web Worker; disable the submit button
     and announce "Creating your vault…").
   - `locked`: unlock form (single labelled passphrase field), wrong-passphrase error with `role="alert"`,
     no option to overwrite the existing vault.
   - `unlocked`: vault summary from **metadata only** — `header.createdAt`, `header.formatVersion`,
     `header.kdf` parameter display, and `adapter.listRecords().length`; manual lock button; idle-timeout
     select; passphrase-change form (new + confirm). No record contents are read or displayed in T-042.
   - `corrupt` / `unavailable`: explanatory, non-destructive messages; no creation or deletion action.
6. **Accessibility (NFR-A11Y-001–003).** One `h1`; every input has a programmatic label; errors are linked
   with `aria-describedby`; state changes are announced in a live region; focus moves to the status/heading
   after create/unlock/lock; all controls are keyboard operable in a logical order with a visible focus
   ring; no colour-only signals; the existing skip link keeps working.
7. **Nav link.** Add exactly one `Vault` link to the primary nav in `app-shell.tsx` (keep `Home`/`Health`),
   and extend the existing app-shell test if one exists.
8. **Boundary guards.** Add tests asserting: no file under `app/(vault)` or `features/vault` imports
   `@/server/**`, `next/headers`, `server-only`, `@trpc/*`, or job features; the vault page module can be
   imported without touching browser globals; the feature makes no `fetch`/`XMLHttpRequest`/WebSocket calls.

---

## 6. Required tests

### 6.1 Component/workflow (Vitest + `fake-indexeddb`, fast injected KDF)

Cover at least:

1. Initial states: `empty` (no header), `locked` (valid header, no key), `corrupt` (malformed meta row),
   `unavailable` (storage failure simulated).
2. Create: success persists a validated header via `mode: "create"` and moves to `unlocked`; creation is
   refused when a header or a record already exists (T-0411 invariant) with a safe message and no
   overwrite; a rejected persist zeroizes the fresh key and does not report success; empty/oversized phrase
   rejected client-side.
3. Unlock: correct phrase unlocks; wrong phrase shows the safe error and stays locked; malformed header maps
   to `corrupt` without creating.
4. Lock: manual lock zeroizes (`vaultKey.length === 0`, `locked === true`), UI shows `locked`, inputs clear.
5. Auto-lock with fake timers: at 9:59 no lock; at 10:00 lock and announcement; activity before expiry
   resets; a custom 1-minute timeout locks at 60s; hidden-then-visible with elapsed > timeout locks;
   unmount clears the timer (no state update after unmount).
6. Passphrase change **with a seeded record**: seed a record via `putRecord(state, "profile", "SYNTHETIC_…")`,
   change the phrase, assert `loadHeader()` equals the new header, the record still decrypts with the
   returned state, the previous phrase no longer unlocks, the new phrase unlocks, and the old state was not
   locked in a way that breaks the new one.
7. Preference: only the numeric idle-timeout key is written; no phrase, key, or plaintext anywhere in
   `localStorage`/`sessionStorage`.
8. A11y: labels resolve for every control, live region text on lock/unlock, disabled/pending states,
   error `role="alert"`.
9. Boundary: no server/tRPC/job imports; no browser globals at module import; no network calls.

### 6.2 Browser E2E (real Chromium, `apps/web/e2e/vault.spec.ts`)

Use synthetic constants only (for example `SYNTHETIC_PHRASE_A`, `SYNTHETIC_PHRASE_B`, a
`UNIQUE_CANARY_SENTINEL_TEXT` marker). Cover at least:

1. `/vault` loads: heading, opt-in copy, and the verbatim vault warning are visible; passphrase input is
   reachable by keyboard.
2. Create → `unlocked`; assert every network request stays same-origin and none contains the phrase; assert
   `localStorage`/`sessionStorage` contain no phrase or plaintext; assert the IndexedDB dump contains only
   header/envelope fields (no phrase, no sentinel).
3. Reload → `locked`; wrong phrase shows the alert and stays locked; correct phrase unlocks.
4. Manual lock → `locked`; unlock again works.
5. Idle auto-lock: install `page.clock`, choose the 1-minute preset, fast-forward 60s → locked + live-region
   announcement; confirm unlocking still works afterwards.
6. Passphrase change (no records in the UI): old phrase fails afterwards, new phrase unlocks, header salt
   changed, record count still consistent.
7. No destructive control exists for an existing vault (no delete/replace in T-042).

Run the E2E suite **3 consecutive times**, all green (the spec must be deterministic; no retries, no
`waitForTimeout`-driven assertions).

---

## 7. Commands and baselines (run sequentially; never concurrently)

```powershell
# 1. Web unit suite — run five consecutive times (timer-based tests); all five must pass
pnpm --filter @applysmart/web test        # x5

pnpm --filter @applysmart/web typecheck   # exit 0
pnpm --filter @applysmart/web lint        # exit 0, 0 problems
pnpm --filter @applysmart/web build       # exit 0; routes must include /vault

# 2. Browser E2E — run three consecutive times; all must pass
pnpm --filter @applysmart/web test:e2e    # x3

# 3. Unchanged package and repository gates
pnpm --filter @applysmart/encryption typecheck
pnpm --filter @applysmart/encryption test                 # 6 files / 54 tests
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1
$new = @(git ls-files --others --exclude-standard | ForEach-Object { (Resolve-Path $_).Path })
& powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1 @new
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/tests.ps1                 # 54/54
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline
```

Baselines that must hold: web unit tests **≥ 138 existing tests all passing plus the new ones** (19 files
today), five consecutive green runs; web typecheck/lint/build exit 0; browser E2E **13 existing tests plus
the new ones**, three consecutive green runs; encryption typecheck exit 0 and **54 tests**; tree and
explicit untracked secret scans `OK` with no findings; CI fixture suite **54/54**; offline subset exit 0 with
`secrets=pass`; `Contracts are up to date.`; `STRUCTURE OK`. No lockfile change, no new dependency, no
secret-scan allowlist or pattern change. Avoid scanner-shaped identifiers: the scanner matches
`(api_key|secret|token|password)` followed by `:`/`=` and 16+ token characters — name variables `phrase`,
never `password = "…"`, and keep the report free of value-like strings.

**Known E2E side effect (`MG-060-001`):** Playwright's `next dev` server rewrites `apps/web/next-env.d.ts`
so its generated imports point at `./.next/dev/types/*`. The file is tracked. After the E2E runs, run
`pnpm --filter @applysmart/web build` once to restore it to the committed form, and never hand-edit it;
report whether the tree was clean afterwards.

---

## 8. Privacy and security requirements (non-negotiable)

- Client-only. No server route, tRPC procedure, cookie, header, or log may carry the phrase, key material,
  plaintext, header, or ciphertext. No analytics, telemetry, or third-party script.
- Keys and plaintext live only in memory; `lock()` is called on manual lock, idle expiry, and best-effort
  page hide. Zeroization is best effort and must be described honestly.
- IndexedDB holds only the validated header and encrypted envelopes (T-041/T-0411 contract). Never store a
  passphrase hint, recovery data, or unencrypted metadata beyond the numeric idle timeout preference.
- No silent writes: the vault is opt-in and T-042 adds no automatic record. FR-VAULT-010.
- Never claim zero-knowledge; never imply the server can recover a lost phrase.
- Error messages are value-free and user-safe; no stack traces, storage names, or crypto internals.
- Bind all outputs as text (React escaping); no `dangerouslySetInnerHTML`.
- Synthetic fixtures only; no real personal data in tests, screenshots, or the report.

---

## 9. Performance and evaluation gate

- Surface real KDF timing: measure `createVault`/`unlockVault` derivation on the owner's machine with the
  default parameters (64 MiB, t=3, p=1) and report median/min/max over at least 3 runs. Reference only; no
  pass/fail threshold is created in this task (T-040 measured ≈196 ms median in Node; browser/Worker timing
  is what T-042 must now capture).
- Report `next build` route output including `/vault`, bundle impact if any is visible in the build log, and
  the total E2E duration.
- Evaluation gate for T-042: component (unit matrix §6.1) PASS; workflow (create → lock → unlock → change
  phrase → auto-lock) PASS; browser E2E (§6.2) PASS in real Chromium; adversarial/at-rest (no phrase or
  plaintext in storage/network, no destructive path, corrupt-header handling) PASS; regression (all
  baselines §7) PASS; performance coexistence with the existing informational 100-record measurement (do
  not change it); AI E2E N/A; ablation N/A. If any required item cannot run, mark it `NOT RUN` with the
  reason — never substitute a mock or a single lucky run.

---

## 10. Environment constraints

- Windows host, PowerShell 5.1-compatible commands; host Node 24 (pinned Node 22 remains unverified debt —
  record the actual version); PowerShell 7 unavailable.
- No dependency install, registry pull, image pull, model download, or browser download. Playwright
  Chromium is already installed; `test:e2e` starts its own `next dev` on `127.0.0.1:3100`.
- Run the web unit suite, the E2E suite, and the CI fixture suite sequentially; do not run
  `scripts/ci.ps1 -Offline` at the same time as `scripts/ci/tests.ps1`.
- The AI service is container-only and untouched; do not run host Python.

---

## 11. Deployment and manual testing

This task changes the running web UI, so a local rebuild/redeploy **is** required after the code is green:

```powershell
docker compose up -d --build web
docker compose ps
Invoke-WebRequest -Uri http://127.0.0.1:3000/health -UseBasicParsing
Invoke-WebRequest -Uri http://127.0.0.1:3000/vault -UseBasicParsing
```

Expected: `web`, `ai`, `redis` healthy; `/health` 200 `{"status":"ok",…}`; `/vault` 200. Do not modify any
Compose file, Dockerfile, published port, or volume. If the rebuild would need a registry pull, stop and
report instead. Report the exact commands, exit codes, and the observed route status so the Manager can give
the owner manual test steps.

---

## 12. Acceptance criteria

1. `/vault` exists in the `(vault)` route group, renders client-side only, and appears in `next build` output
   with a primary-nav link.
2. First-time creation works with explicit warnings and the verbatim `PRIVACY.md` copy; creation is refused
   when a vault already exists (no overwrite, no orphan) and the failure is honest.
3. Unlock, manual lock, and idle auto-lock (default 10 minutes, preset-configurable) work; auto-lock is
   deterministic in unit tests and in Playwright; a locked vault requires the phrase again; a reload is
   locked.
4. Passphrase change uses `changePassphrase` + `saveHeader({ mode: "rewrap", state })`; records survive; the
   old phrase stops working; the previous state is not locked in a way that destroys the shared key.
5. No phrase, key, or plaintext is written to storage, URLs, logs, or the network; at-rest and network
   assertions prove it in a real browser.
6. Accessibility: labelled controls, live-region announcements, keyboard operability, visible focus, and
   `role="alert"` errors, verified by unit and browser tests.
7. All baselines in §7 pass with the exact commands listed; only §4 files changed; no new dependency or
   lockfile change; tree and untracked secret scans clean; no Git write.
8. `reports/implementation/T-042.md` is complete and honest (states, commands, counts, 5× unit and 3× E2E
   runs, KDF timings, deployment evidence, limitations, no `VERIFIED` claim).

---

## 13. STOP conditions

Stop and report (do not weaken a gate) if:

- a change appears necessary outside §4, or a new dependency/manifest/lockfile change seems required;
- the vault UI would need server code, a tRPC change, or contract regeneration;
- auto-lock cannot be made deterministic (do not replace it with sleeps or retries);
- a test can only pass by loosening an assertion, skipping a case, or adding a retry;
- real Chromium cannot launch, or the E2E server port conflicts with the running stack;
- the Docker rebuild needs a registry pull or would modify Compose/Dockerfile/ports;
- a phrase, key, or real personal data is encountered (never print it);
- the suite fails after a correct fix (report the exact failure; do not rerun until green);
- the task cannot be finished honestly in one session.

---

## 14. Report format

Write `reports/implementation/T-042.md`:

```markdown
# Implementation Report — T-042

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## What was built
- route group/page, nav link, session hook, auto-lock, passphrase change, states, copy

## API and invariants honoured
- createVault/unlockVault/changePassphrase/lock usage; saveHeader modes (create/rewrap; replace not used);
  no lock of the previous state after changePassphrase

## Files created or modified

## Commands run
- command — exact result/exit code
- five unit runs (file/test counts) and three E2E runs (test counts)

## Acceptance criteria
- [ ] AC-1 … AC-8 — evidence

## Test matrix
- unit matrix (§6.1) and browser matrix (§6.2)

## Evaluation gate
- component / workflow / browser E2E / adversarial-at-rest / regression results
- AI E2E: N/A; ablation: N/A
- KDF timing (median/min/max, n, environment) and build output

## Privacy and security review
- what is stored where, what is never stored, at-rest and network evidence, residual risks

## Deployment evidence
- rebuild command, container states, /health and /vault status codes

## Deviations

## Limitations, risks, and follow-ups
- record-bearing rewrap browser coverage (UI records land in T-043/T-044), single-tab assumption,
  best-effort zeroization, Node 22/PS 7 debt

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-042's independent review and the Manager gate follow; T-043 and all later tasks are not
authorized by this prompt.
