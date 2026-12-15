# T-040 — Vault crypto core and test vectors

**Status:** `READY`
**Type:** Vault / client-only cryptography
**Dependencies:** T-002 (`VERIFIED`), T-006 (`VERIFIED` via T-0061/T-0061A, RV-055)
**Decisions:** D-010 (owner-approved architecture: Argon2id KEK, wrapped vault key, per-record HKDF,
AES-256-GCM; KDF parameters and library validated at implementation; no passphrase recovery in MVP),
D-025 (no accounts, no recovery), PRIVACY.md §5 (vault format and rules)
**Evaluation gate:** Deterministic crypto component tests, a vault-lifecycle workflow test, known-answer
vectors from published standards, adversarial tamper tests, the client-only boundary test, and a measured
KDF timing benchmark. No model, GPU, or AI evaluation applies.
**Owner questions:** OQ-005/OQ-019 (parameters/library/no recovery) are answered by the owner's D-010
decision: parameters and library are validated at implementation (this task, reviewed independently) and
there is no passphrase recovery in the MVP. Do not add a recovery key.

---

## 1. Read before editing

1. `AGENTS.md` §3.1, §3.2, §3.3, §3.4, §3.7, §3.8, §3.9, §6, §7, §9.
2. `PRIVACY.md` §4.2 and §5 (5.1 primitives, 5.2 parameters, 5.3 vault format v1, rules, lock).
3. `THREAT_MODEL.md` TM-024 (offline brute force), vault-related threats.
4. `ARCHITECTURE.md` boundary rules (`packages/encryption` is client-only; never imported by server code).
5. `SPEC.md` FR-VAULT-002/003/007/009, NFR-SEC-013.
6. `DECISIONS.md` D-010, D-025, D-026; `NOTES.md` T-040, T-041, T-042, T-043; `REVIEW.md` vault items.
7. Existing package conventions: `packages/contracts/package.json`, `packages/contracts/tsconfig.json`,
   `packages/contracts/vitest.config.ts`, `tsconfig.base.json`, `pnpm-workspace.yaml`,
   `packages/encryption/README.md`, `scripts/verify-structure.ps1`.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Implement `@applysmart/encryption`, the client-only vault cryptography package, with no UI and no storage:

- Argon2id passphrase KDF producing a 32-byte KEK, run in a Web Worker wrapper over an audited WASM
  Argon2 implementation (no custom Argon2 code, no PBKDF2 fallback).
- Random 32-byte vault key wrapped/unwrapped with AES-256-GCM using the KEK, bound to canonical header
  AAD.
- Per-record keys derived with HKDF-SHA-256 (WebCrypto) from the vault key, record ID, and record type.
- Record encryption/decryption with AES-256-GCM, random 96-bit nonce, record AAD, versioned header and
  record formats exactly as specified in `PRIVACY.md` §5.3.
- Passphrase change re-wraps the same vault key with a new salt/KEK; existing records remain decryptable
  without re-encryption.
- Lock/zeroization helpers that drop key references and zero byte buffers where possible.
- Strong input validation, stable error codes, and value-free errors (never echo passphrases, keys,
  plaintext, or ciphertext bodies).
- Published known-answer tests (KDF, HKDF, AES-256-GCM), round-trip and tamper tests, weak-parameter
  rejection, nonce uniqueness, worker protocol tests, the server-import boundary test, and a measured
  KDF timing benchmark.

---

## 3. Package and file contract

**Allowed files**

```text
packages/encryption/**
apps/web/** tests (only if a boundary test must live there; prefer packages/encryption/tests)
pnpm-lock.yaml
package.json                  (root: only if a workspace script is strictly required; no new dependency here)
reports/implementation/T-040.md
```

**Nothing else.** Do not modify `scripts/**`, `.github/**`, `services/**`, `apps/web` application code,
`infra*/**`, lockfiles other than `pnpm-lock.yaml`, planning documents, datasets, or prompts. Do not
change `.node-version`, `packageManager`, or the TypeScript/Vitest major versions already pinned.

**Package shape (follow `packages/contracts` conventions)**

- `packages/encryption/package.json`: name `@applysmart/encryption`, `private: true`, `type: "module"`,
  `main`/`types`/`exports` pointing at `./src/index.ts`, scripts `test` (`vitest run`) and `typecheck`
  (`tsc --noEmit`). Dev dependencies pinned to the repo versions (for example `typescript` `5.9.3`,
  `vitest` `5.1.2`, `@types/node` `22.20.8`). One runtime dependency only: the audited Argon2 WASM
  library, exact-pinned (no `^`/`~`).
- `packages/encryption/tsconfig.json` extending `../../tsconfig.base.json` (strict flags inherited;
  explicit `lib`/`types` as needed; no `any` escapes).
- `packages/encryption/vitest.config.ts`; tests under `packages/encryption/tests/**` (or `src/**/*.test.ts`);
  use the Node test environment (`// @vitest-environment node` or config) so WebCrypto is the real Node
  WebCrypto, not a stub.
- `packages/encryption/README.md`: update to describe the package, the selected library and pinned
  version, the public API, and the "client-only, never import from server code" rule.
- Suggested source layout (names may vary, keep it small and readable):
  `src/format.ts` (header/record types, schema validation, base64url), `src/kdf.ts` (Argon2 wrapper),
  `src/kdf.worker.ts` (worker entry) + `src/kdf-client.ts` (worker protocol client),
  `src/vault.ts` (create/unlock/change-passphrase/lock), `src/records.ts` (record encrypt/decrypt),
  `src/errors.ts` (stable codes), `src/index.ts` (public exports).

**Library selection (implementation-time validation, recorded for independent review)**

- Choose an audited, actively maintained WebAssembly Argon2id implementation (for example
  `argon2-browser` or an approved equivalent — `PRIVACY.md` §5.1 names `argon2-browser` as an example).
  Verify it is a WASM build of the reference Argon2 implementation, supports Argon2id v1.3 with
  memory/iterations/parallelism control and 32-byte output, bundles its WASM locally (no CDN or runtime
  fetch), has no install/postinstall network or script side effects you cannot audit, and carries a
  permissive license compatible with the project (MIT/Apache-2.0/BSD/ISC; reject copyleft).
- Record in the report: library name, exact version, license, why chosen, bundle/runtime form, and any
  transitive dependency added. **Network is authorized only to `https://registry.npmjs.org`** for
  installing this one library into `@applysmart/encryption` with pnpm (`pnpm add --filter
  @applysmart/encryption <name>@<exact> --save-exact`), plus its transitive dependencies as resolved by
  pnpm. No other network access. If the registry is unreachable or no candidate satisfies these
  constraints, STOP and report `BLOCKED` with the candidates checked — do not substitute PBKDF2, do not
  hand-write Argon2, and do not vendor a copy from an unverified source.
- Keep the lockfile consistent; do not run a full re-resolve beyond this addition. Do not change any
  other package version.

---

## 4. Cryptographic contract (binding)

Follow `PRIVACY.md` §5.3 exactly. No custom cryptographic algorithms; only the audited WASM Argon2id
library and WebCrypto (`crypto.subtle` AES-GCM, HKDF, `crypto.getRandomValues`).

**Header v1 (unencrypted, integrity-bound as wrapped-key AAD)**

- Fields: `formatVersion` (1), `kdf` (`algorithm: "argon2id"`, `salt` base64url of 16 random bytes,
  `memoryKiB`, `iterations`, `parallelism`, `hashLength` 32), `wrappedKey` (`nonce` 12 random bytes
  base64url, `ciphertext` base64url = 32-byte key + 16-byte tag), `createdAt` (ISO-8601), optional `label`.
- Wrapped-key AAD = canonical encoding of (`formatVersion`, all KDF params, salt, `createdAt`). Define
  one deterministic canonicalization (fixed field order, exact separators, UTF-8 bytes) and document it;
  both wrap and unwrap must use the same function.
- Defaults: `memoryKiB = 65536`, `iterations = 3`, `parallelism = 1`, `hashLength = 32`, salt 16 bytes.
  Parameters are stored per vault so they can evolve.
- Reject on import: missing/extra fields, wrong types, `algorithm != "argon2id"`, `formatVersion != 1`,
  `parallelism != 1`, `hashLength != 32`, `memoryKiB < 19456` (19 MiB), `iterations < 2`, implausibly
  large values (document the upper bounds), invalid base64url, wrong salt/wrapped-key byte lengths.
  Stable, value-free error codes (for example `E_VAULT_FORMAT`, `E_VAULT_WEAK_KDF`,
  `E_VAULT_BAD_PASSPHRASE`, `E_VAULT_TAMPERED`, `E_VAULT_KDF_FAILED`).

**Record v1**

- Fields: `id` (UUID v4 string), `type` (one of `profile | resume | answer | job_description |
  application | preference`), `version` (1), `nonce` (12 random bytes base64url), `ciphertext`
  (base64url), `createdAt`, `updatedAt`.
- Record key = HKDF-SHA-256(vaultKey, salt = UTF-8(record id), info = `applysmart/record/v1/<type>`),
  extract+expand as WebCrypto HKDF derives a 256-bit AES-GCM key.
- Record AAD = UTF-8(`<formatVersion>|<type>|<id>`), with `formatVersion` the header format version.
- Fresh random 12-byte nonce for every write; never reuse (nonce, key) pairs.
- AES-256-GCM with 128-bit tag; include the tag in `ciphertext`; reject truncated/decoded lengths that
  are not ciphertext+16.

**Vault operations**

- `createVault(passphrase)`: random 16-byte salt → Argon2id KEK → random 32-byte vault key → wrap with
  AES-256-GCM → header. Returns header plus in-memory vault state (keys) that the caller can lock.
- `unlockVault(passphrase, header)`: validate header → derive KEK in the worker → unwrap vault key. A
  wrong passphrase must fail as `E_VAULT_BAD_PASSPHRASE` (an authentication failure of unwrap); tampered
  header/wrapped key fails as `E_VAULT_TAMPERED` or the format/weak-parameter codes as appropriate; do
  not leak whether a specific field failed in a way that echoes values.
- `changePassphrase(state, newPassphrase)`: new 16-byte salt, new KEK, re-wrap the same vault key, new
  header with preserved `formatVersion` and new `createdAt`; records stay byte-identical and remain
  decryptable.
- `lock(state)`: drop key/plaintext references and zero `Uint8Array` buffers where possible.
- Passphrase input: accept strings; encode as UTF-8; reject empty or over a documented byte bound (for
  example > 1024 bytes) with a stable code; do not trim or normalize otherwise unless documented and
  tested; test non-ASCII passphrases.
- **Worker wrapper:** the Argon2 call runs in a dedicated module worker (`new Worker(new URL(...),
  { type: "module" })`) through a small typed message protocol (`{ id, type: "derive", passphrase,
  salt, params }` → `{ id, ok, key }` / `{ id, ok: false, code }`). Passphrases and keys must not be
  logged; error replies carry codes, not input values. Extract the message handler so it is unit-testable
  in Node; do not reference `window`/`document`/Node-only APIs in package source. Keep the passphrase
  transferable-free (structured clone strings) and clear local buffers after use where possible.

---

## 5. Required tests (Vitest, all deterministic, synthetic data only)

1. **Known-answer vectors (cite the published source in test comments; do not invent constants):**
   - Argon2id: at least one published \(m, t, p\) KDF output vector compatible with the library API
     (for example the Argon2 reference/PHC test vectors or RFC 9106 examples; if RFC 9106's secret/ad
     vector is not supported by the library API, use reference vectors matching the API and say so).
     Assert exact 32-byte output equality.
   - HKDF-SHA-256: RFC 5869 test case 1 (IKM/salt/info/OKM) through WebCrypto HKDF; plus a vector for
     the record-key derivation shape (`info = applysmart/record/v1/<type>`, `salt = record id`).
   - AES-256-GCM: at least one published NIST/RFC test vector (key, IV, AAD, plaintext → ciphertext+tag)
     matching the construction used.
2. **Round-trip and workflow:** create → unlock with correct passphrase → encrypt/decrypt several record
   types → change passphrase → old passphrase fails → new passphrase unlocks and old records decrypt
   unchanged → lock zeroes/clears state. Include a tampered header and a wrong-record-type decrypt.
3. **Wrong passphrase:** fails with the stable error code for a range of passphrases; never returns a key.
4. **Tamper matrix:** flip one bit in header field (each KDF param, `createdAt`, `formatVersion`), salt,
   wrapped-key nonce/ciphertext/tag, record `nonce`, `ciphertext`, tag, AAD fields (`type`, `id`,
   `formatVersion`); truncated ciphertext/tag; malformed base64url; oversized fields. Every case must
   fail closed (no plaintext, stable code).
5. **Weak KDF parameter rejection on import:** `memoryKiB` 19456 boundary (accept) vs 19455 (reject);
   `iterations` 2 vs 1; `parallelism` 2; `hashLength` 64; `algorithm` `"argon2i"`; unknown
   `formatVersion`; missing/extra fields; invalid types. Also very large values (documented bounds).
6. **Nonce and salt uniqueness:** e.g. 200+ record encryptions → all nonces unique and 12 bytes; two
   vault creations → distinct salts and wrapped keys; identical plaintexts encrypt to different
   ciphertexts.
7. **Worker protocol:** handler unit tests for success and error paths, malformed messages, unknown
   message types, and that error replies contain only a code (no passphrase/key fragments). If Node
   cannot instantiate a browser `Worker`, test the handler and message client with a stub; record browser
   Worker execution as `NOT RUN` (no browser download).
8. **Client-only boundary:** a test that scans tracked source under `apps/web/src/server`,
   `apps/web/src/app/api`, `services/ai/src`, and `services/ai/evals` (plus any future server dirs it can
   discover) for imports of `@applysmart/encryption` or `packages/encryption` and fails if any match
   exists; include a negative fixture (seeded string/import) proving the scanner actually detects one.
   Also assert `package.json` has no `preinstall`/`install`/`postinstall` script in this package.
9. **No-network / no-secret-logging static checks:** scan `packages/encryption/src` for `fetch(`,
   `XMLHttpRequest`, `WebSocket`, `sendBeacon`, `EventSource`, `localStorage`, `sessionStorage`,
   `indexedDB`, `console.` and `process.env`; all must be absent (no storage in T-040; no network; no
   logging). Allow a single documented exception only if strictly needed and approved in the report.
10. **Input validation:** non-string passphrase, empty passphrase, oversized passphrase (over the
    documented bound), non-object header, invalid timestamps, invalid record type/id → stable codes.
11. **KDF timing benchmark (measured, not asserted as a pass/fail threshold):** run the default
    parameters (64 MiB, 3 iterations, p=1) at least 5 times in Node, report min/median/max milliseconds,
    the library/version, Node version, CPU identifier, and parameters; compare with the 500–1000 ms
    target. If it is far outside the target (for example < 100 ms or > 3000 ms), report the measurement
    and recommend parameter calibration instead of silently changing `PRIVACY.md` defaults. Mark
    browser/low-end device timing `NOT RUN` (to be measured in T-042/T-017).

Use synthetic passphrases (`SYNTHETIC_…`) and synthetic plaintext only. Never include real personal
data, real keys, or fixtures copied from a live vault.

---

## 6. Evaluation gate

- **Component evaluation:** unit tests for KDF, wrapping, HKDF, AES-GCM, format validation, errors,
  vectors, tamper matrix, uniqueness, worker handler, static checks — all pass.
- **Workflow evaluation:** create → unlock → encrypt/decrypt → change passphrase → lock test — pass.
- **AI end-to-end evaluation:** N/A (no model, no AI workflow).
- **Browser E2E:** NOT RUN in this task unless an already-installed Playwright browser is available without
  downloading; the worker wrapper is verified at unit level and browser timing/execution is recorded
  `NOT RUN` with the reason. Do not install browsers.
- **Regression evaluation:** none of the existing suites change; confirm the baselines stay green.
- **Adversarial/security evaluation:** tamper matrix, weak-parameter rejection, malformed inputs, boundary
  scanner with negative fixture, no-network/no-logging scan, error messages value-free.
- **Performance/cost:** measured KDF timing table as above; no cloud cost (local WASM only).
- **Model/architecture ablation:** N/A.

---

## 7. Security and privacy requirements

- Passphrase, KEK, vault key, record keys, and plaintext never leave the browser process/worker and are
  never logged, transmitted, persisted, or included in error messages or stack-visible data.
- No network APIs, no storage APIs, no telemetry, no analytics, no CDN fetch, no `eval`/`new Function`.
- Use only audited library + WebCrypto; no custom crypto primitives; reject weak parameters; validate
  every parsed field at the boundary.
- Error codes are stable and value-free; no field values or lengths that could leak secrets beyond what
  the format requires.
- Tests use obvious synthetic values; CI fixtures remain safe; no secret scanner allowlist additions.
- Threat mapping: TM-024 (weak passphrase → calibrated Argon2id, parameter bounds), NFR-SEC-013,
  FR-VAULT-009.

---

## 8. Numbered steps

1. `git status --short` (tree is clean at `e34052c`; confirm no unexpected files).
2. Inspect the package conventions listed in §1.
3. Choose and install the audited Argon2id WASM library (exact pin, registry-only network); record
   version/license/rationale; verify the WASM is bundled locally.
4. Scaffold `packages/encryption` (`package.json`, `tsconfig.json`, `vitest.config.ts`, README).
5. Implement `format.ts`, `errors.ts`, `kdf.ts`, `kdf.worker.ts`, `kdf-client.ts`, `vault.ts`,
   `records.ts`, `index.ts` per §4.
6. Write the tests in §5 and the KDF benchmark.
7. Run §9 and capture exact output.
8. Re-run the two probes that proved the previous CI fixes still hold: `scripts/ci/tests.ps1` (54/54) and
   the offline subset (structure, contracts, web, secrets, lockfile).
9. Confirm only allowed files changed; no Git write.
10. Write `reports/implementation/T-040.md`.
11. Stop. Do not start T-041 or any later task.

---

## 9. Required commands and baselines

```powershell
pnpm --filter @applysmart/encryption typecheck
pnpm --filter @applysmart/encryption test
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
pnpm run verify:structure
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/tests.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline
```

Baselines to preserve: web **16 files / 107 tests**, lint/typecheck/build exit 0; contracts check
`Contracts are up to date.`; `STRUCTURE OK`; `scripts/ci/tests.ps1` **54/54**; offline subset exit 0 with
all selected steps `pass`. The AI service/evals suites are untouched and are not required here (the full
offline pipeline is optional and is not weakened if skipped).

---

## 10. Environment constraints

- Windows host with PowerShell 5.1-compatible scripts; Node 24 host (pinned Node 22 remains unverified
  environment debt — do not claim Node 22 evidence; record the actual Node version).
- Python/AI work is container-only and not touched here.
- No model, GPU, Compose start, image pull, browser download, or dependency other than the single
  Argon2 WASM library. Network is authorized only to `https://registry.npmjs.org` for that install.
- No commit, push, tag, reset, or other Git write.

---

## 11. Docker deployment and manual testing

- **Deployment required:** No. No runtime, API, UI, config, or Compose change; nothing new is exposed to
  the running Mode A stack. Do not rebuild or redeploy containers.
- **Manual testing:** None for the user; the package is not wired into UI until T-042. State this in the
  report.

---

## 12. Acceptance criteria

1. `@applysmart/encryption` implements the D-010 / PRIVACY.md §5 vault format v1 (Argon2id KEK, wrapped
   vault key with canonical AAD, per-record HKDF, AES-256-GCM with AAD, random 12-byte nonces, versioned
   header/record) and nothing else.
2. The selected library is audited, exact-pinned, licensed permissively, bundled locally, and recorded
   with version/license/rationale; no custom crypto or PBKDF2 fallback exists.
3. A known-answer test for Argon2id, HKDF-SHA-256, and AES-256-GCM passes with cited published vectors.
4. The create/unlock/encrypt/decrypt/change-passphrase/lock workflow test passes; wrong passphrase fails
   with a stable code; after change-passphrase old passphrase fails, new succeeds, and records are
   unchanged and decryptable.
5. Every tamper case fails closed with a stable value-free code; weak/unknown parameters are rejected on
   import; nonces and salts are unique across the required sample.
6. Worker handler tests pass; the browser Worker execution is either verified without downloading
   anything or explicitly recorded `NOT RUN` with reason.
7. Boundary test proves no server code imports the package (with a negative fixture); static checks prove
   no network/storage/logging APIs are used in `packages/encryption/src`; no `postinstall` scripts exist.
8. KDF benchmark is measured and reported honestly with parameters/version/hardware/runtime; browser
   timing is `NOT RUN` with reason; no unmeasured claim is made.
9. All §9 commands pass with the stated baselines; only allowed files changed; no Git write.
10. `reports/implementation/T-040.md` is complete and honest (actual outputs, vectors' sources, library
    provenance, NOT RUN items, limitations).

---

## 13. STOP conditions

Stop and report (do not guess, do not substitute) if:

- the registry is unreachable or no candidate library satisfies the audited/WASM/Argon2id/license/local-
  bundle/no-postinstall constraints (do not use PBKDF2, do not hand-implement Argon2, do not copy an
  unverified source);
- the dependency would require changing the locked toolchain, Node version, or other package versions;
- published known-answer vectors cannot be established without inventing constants;
- the implementation would need custom cryptography, server involvement, or early storage/UI work;
- any change outside the allowed paths seems necessary;
- KDF measurements challenge the documented defaults in a way that requires a product/security decision;
- a real secret or personal data is encountered (do not print it);
- the task cannot be completed honestly in one session.

---

## 14. Report format

```markdown
# Implementation Report — T-040

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## Library selection
- name, exact version, license, provenance/WASM bundling, why chosen, transitive deps

## Crypto design
- public API, header/record formats, canonical AAD, error codes, worker protocol

## Files created or modified

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Tests
- package tests — counts
- vectors — sources and results
- workflow/tamper/weak-parameter/uniqueness/worker/boundary/static checks — results
- KDF benchmark — parameters, runs, min/median/max ms, Node version, CPU
- Regression — baselines
- Not run — reason (browser Worker/timing, etc.)

## Evaluation gate
- Component, workflow, adversarial/security, regression, performance/cost
- AI E2E and browser E2E: N/A or NOT RUN with reason
- Ablation: N/A

## Privacy and security review
Data handled, what stays in memory, what is never logged/sent/stored, error surfaces, residual risks.

## Deviations

## Limitations, risks, and follow-ups
CI does not yet run the package tests (scripts/** out of scope); browser timing; T-041 storage; T-042 UI.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-041 and all later tasks are not authorized by this prompt.
