# T-006 — CI baseline and dependency/security scanning

**Status:** `READY`
**Type:** Platform / CI infrastructure
**Dependencies:** T-002, T-003, T-004 (all `VERIFIED`)
**Decisions:** D-023 (private GitHub repository; owner configures the remote), D-019 (no telemetry)
**Manager split (2026-12-15):** this task delivers and verifies the CI **pipeline** locally/offline. The
first hosted run on a clean checkout is `T-006A`, which stays `BLOCKED` until the owner configures the
D-023 remote and confirms OQ-013. Do not claim a hosted run here.
**Evaluation gate:** the pipeline runs the deterministic gates and the gate logic is fixture-tested.
No model, no GPU, no live network scan is claimed.

---

## 1. Read before editing

1. `AGENTS.md` §3.1, §3.3, §3.5, §3.7, §3.8, §6, §7.
2. `SPEC.md` NFR-DEV-004, NFR-SEC-012, NFR-EVAL-005.
3. `EVALS.md` §2.1, §3, §6.5, §11, §12 (fast deterministic layers vs real-model gates).
4. `ARCHITECTURE.md` §7 (contract drift), §12 (evaluation), §16 (local modes).
5. `PRIVACY.md` §6.5 (evaluation/CI artifacts) and `THREAT_MODEL.md` TM-015/TM-023.
6. `DECISIONS.md` D-023, D-019; `NOTES.md` T-006 and T-006A; `REVIEW.md` §8.6.
7. Existing tooling: `scripts/verify-structure.ps1`, `scripts/generate-contracts.ps1 -Check`,
   `scripts/test-verify-structure.ps1`, `package.json`, `services/ai/Dockerfile`, `services/ai/uv.lock`.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Create one provider-neutral CI entry point and the GitHub Actions wrapper that invokes it:

- `scripts/ci.ps1` runs every deterministic gate this repository already owns — structure, contract
  drift, web lint/typecheck/test/build, AI Ruff/mypy/tests, fast evaluation suites, secret scan,
  lockfile consistency — in a fixed order, with machine-readable status, value-free output, and
  deterministic exit codes.
- Dependency and image scans are **gates** whose decision logic is local and fixture-tested; the
  scanners themselves run in the workflow, not on the developer host.
- `.github/workflows/ci.yml` is least-privilege, action-ref-locked, and invokes the same script so the
  local and hosted paths cannot diverge.

No application code, dependency, lockfile, dataset, model, or planning document changes.

---

## 3. Requirements

### 3.1 `scripts/ci.ps1` contract

```
param(
  [switch]$Offline,
  [string[]]$Only = @(),
  [string]$AuditPnpm,
  [string]$AuditPip,
  [string]$ImageReport,
  [switch]$Json
)
```

- **Step names (stable, ordered):** `structure`, `contracts`, `web`, `ai`, `evals`, `secrets`,
  `lockfile`, `audit`, `image`.
  - `structure` → `scripts/verify-structure.ps1`
  - `contracts` → `scripts/generate-contracts.ps1 -Check` (must not write artifacts)
  - `web` → `pnpm --filter @applysmart/web lint`, `typecheck`, `test`, `build`
  - `ai` → AI container: `ruff check --no-cache src tests`, `mypy --cache-dir=/tmp/mypy-cache src`,
    `pytest` (service suite); then the evals suite with `PYTHONPATH=src:evals`
  - `evals` → dataset validator (`VALIDATION OK`), `python -m suites.workflow.run --scenarios
    fixtures/workflow --json`, `python -m suites.adversarial.run --json` (zero-tolerance counters must
    be 0), `python -m suites.e2e.run --scenarios fixtures/e2e --json` (5/5, mock/harness)
  - `secrets` → §3.2
  - `lockfile` → §3.4
  - `audit` → §3.3, only when `-AuditPnpm`/`-AuditPip` are provided
  - `image` → §3.3, only when `-ImageReport` is provided
- **Statuses:** `pass`, `fail`, `not_run` (with a value-free `reason`). Never emit `pass` for a skipped
  step.
- **Exit codes:** `0` all executed steps pass (a `not_run` step is allowed only with `-Offline` and is
  reported); `1` any step fails; `2` invalid arguments or a missing local prerequisite (for example no
  `pnpm`, no Docker image `applysmart-ai:test`).
- **Offline mode:** `-Offline` marks `audit`/`image` `not_run` with `reason=offline` and still runs every
  other step. Without `-Offline`, a missing audit/image input is a **failure**, not a skip, so CI cannot
  silently drop a scan.
- **`-Only`:** runs the named subset in canonical order; unknown names are an argument error (`2`).
- **`-Json`:** prints one JSON object `{"steps":[{"name","status","exitCode","detail"}],"ok":bool}`
  with no payload text, no secret values, no full command output. Without `-Json`, print one line per
  step plus a summary.
- **Determinism:** no timestamps in the JSON, no environment-dependent ordering, no colors in captured
  output.
- **Failure containment:** a failing step stops later steps by default (CI should fail fast), but the
  JSON still reports every step up to the failure. Add `-KeepGoing` only if it makes the report clearer;
  do not use it to hide a failure.

### 3.2 Secret scan (`scripts/ci/secret-scan.ps1`)

- Scans tracked files only (`git ls-files`; read-only Git is allowed) plus any explicit `-Path` list for
  tests. Skip binary files and `node_modules`, `.venv`, `.git`, and build output.
- Deterministic pattern set: private-key headers, AWS access-key IDs, GitHub tokens (`ghp_`, `gho_`,
  `ghs_`), OpenAI/Anthropic-style keys, Google API keys, generic `(api[_-]?key|secret|token|password)\s*[:=]\s*<value>`
  assignments, and connection strings with embedded credentials.
- Allowlist by exact path + pattern: `.env.example` placeholders, documented synthetic fixtures, and
  test canaries clearly marked `SYNTHETIC_`. No allowlist entry may match a live-looking credential.
- Output: `path:line:patternName` only. Never echo the matched text, even truncated.
- Exit `1` on any finding; `0` otherwise. A seeded fake secret must fail; the current tree must pass.

### 3.3 Dependency/image gate (`scripts/ci/audit-gate.ps1`)

- Parse `pnpm audit --json` (`advisories` map with `severity`) and pip-audit JSON
  (`dependencies[].vulns[]`) from the provided files. Missing/empty/malformed JSON is a **failure**.
- Fail on pnpm `high`/`critical`; pip-audit has no reliable severity field, so fail on any vuln and
  report the count and package names only (never the advisory payload).
- Parse a Trivy image report if `-ImageReport` is supplied: fail on `HIGH`/`CRITICAL`; report counts.
- Report `pass`/`fail` plus counts; no CVE text, package payload, or scan log.
- The gate functions must be callable from tests with synthetic fixtures (a high finding, a critical
  finding, a clean result, malformed JSON).

### 3.4 Lockfile consistency (`scripts/ci/lockfile-check.ps1`)

- Verify `pnpm-lock.yaml`, `services/ai/uv.lock`, and the Dockerfiles' pinned base-image digests exist.
- Parse `pnpm-lock.yaml` line-wise to confirm every root and `apps/web` manifest dependency name appears
  under its importer with the same specifier, and that `lockfileVersion` and `packageManager` are
  present. Report a deterministic, value-free mismatch list.
- Do not run `pnpm install`; do not modify the lockfile. This is a consistency check, not a re-resolve.
- A seeded fixture (temp copy) with a removed/changed specifier must fail.

### 3.5 Workflow (`.github/workflows/ci.yml`)

- Trigger on `push` and `pull_request` for the default branch; `permissions: contents: read`;
  `concurrency` with cancel-in-progress; `timeout-minutes` on the job.
- `runs-on: ubuntu-latest`; steps use `pwsh` (preinstalled) and Docker for the AI test image.
- Steps: checkout → Node 22 + pnpm → `pnpm install --frozen-lockfile` → build
  `applysmart-ai:test` (`docker build --target test`) → `pwsh -File scripts/ci.ps1 -Only
  structure,contracts,web,ai,evals,secrets,lockfile` → capture `pnpm audit --json` → export the AI
  environment and run pip-audit → Trivy image scan → `pwsh -File scripts/ci.ps1 -Only audit,image` with
  the captured files.
- **No secrets** referenced or required; the workflow token is read-only.
- **Action refs:** every `uses:` must match an entry in `scripts/ci/actions.lock.json`
  (`{"actions/checkout": "v4.2.2", ...}`) exactly — no `@main`, `@latest`, floating major tags, or
  unlisted actions. The lock records the exact ref used; changing a ref requires updating the lock in
  the same change. Because the host has no network, do not invent commit SHAs; record the exact release
  tag and add a note that SHA pinning is completed in `T-006A` when the owner has network access.
- **Scanner pins:** the pip-audit and Trivy steps use exact version tags recorded in the same lock file.
  Do not invent digests.
- No artifact upload unless it is the value-free CI summary; no payloads, logs of request bodies, or
  environment dumps.

### 3.6 Workflow structural lint (`scripts/ci/workflow-lint.ps1`)

Deterministic text lint (no YAML dependency) that fails if:

- the workflow references an action ref not present in `actions.lock.json`, or vice versa;
- `permissions:` is missing or grants more than `contents: read`;
- `pull_request_target` appears;
- a `run:` block interpolates `${{ secrets.* }}` or `${{ github.event.* }}` directly;
- `continue-on-error: true` or `|| true` masks a gate step;
- a job lacks `timeout-minutes`;
- tabs are used for indentation, or the file lacks `name:`, `on:`, `jobs:`.

State clearly in the report that this is a structural lint, **not** a YAML parse; a real parse and the
hosted run are `NOT RUN` and belong to `T-006A`.

### 3.7 Tests (`scripts/ci/tests.ps1` or `scripts/ci/CiTests.ps1`)

PowerShell tests runnable offline, with temp fixtures only (no repo mutation):

- secret scan: seeded AWS key, GitHub token, private key → fail; `.env.example` placeholder → pass;
  finding output contains path/line/pattern but not the value;
- audit gate: high, critical, moderate-only, clean, malformed JSON, missing inputs;
- lockfile check: current tree pass; temp copy with a changed specifier fail; missing lockfile fail;
- workflow lint: current workflow pass; temp copies with an unlisted action, `permissions: write-all`,
  `pull_request_target`, and a secret interpolation each fail;
- `ci.ps1 -Only` argument validation and `-Offline` status reporting (audit/image `not_run`, exit 0 only
  when the executed steps pass);
- no network sockets opened by the deterministic steps (assert by inspection of the commands; no live
  network test is attempted).

---

## 4. Allowed files

```text
.github/workflows/**
scripts/ci.ps1
scripts/ci/**
package.json                    (add the "ci" script only; no dependency change)
services/ai/pyproject.toml      (CI/test config only, if strictly required)
reports/implementation/T-006.md
```

Nothing else. Do not modify `pnpm-lock.yaml`, `uv.lock`, application code, datasets, evaluators,
Compose files, Dockerfiles (the workflow consumes them as-is), or planning documents.

---

## 5. Numbered steps

1. `git status --short` (tree is clean except reviewed T-013C1 changes; confirm no unexpected files).
2. Write the helper scripts (secret scan, audit gate, lockfile check, workflow lint) as focused,
   testable PowerShell functions.
3. Write `scripts/ci.ps1` composing them and the documented gates.
4. Write `.github/workflows/ci.yml` and `scripts/ci/actions.lock.json`.
5. Add the `ci` script to `package.json` (`powershell -NoProfile -ExecutionPolicy Bypass -File
   scripts/ci.ps1`).
6. Write the offline test script covering §3.7.
7. Run §6 and capture exact output.
8. Confirm only allowed files changed.
9. Write `reports/implementation/T-006.md`.
10. Stop. Do not start T-006A or any later task.

---

## 6. Required tests and commands

Run offline. Do not install packages, pull images, or execute the workflow.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/tests.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Offline -Json
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Only structure,contracts,secrets,lockfile,audit,image -Offline
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Only nope        # exit 2
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src applysmart-ai:test /app/.venv/bin/pytest -q -p no:cacheprovider
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test /app/.venv/bin/pytest -q -p no:cacheprovider
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals applysmart-ai:test sh -c "/app/.venv/bin/ruff check --no-cache src evals; /app/.venv/bin/mypy --cache-dir=/tmp/mypy-cache src evals"
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai/evals -e PYTHONPATH=/repo/services/ai/evals applysmart-ai:test /app/.venv/bin/python -m datasets.validate
pnpm run verify:structure
```

Baselines to preserve: web **16 files / 107 tests**, lint/typecheck/build exit 0; AI service suite
**353 passed + 1 skipped**; full mounted suite with evals on `PYTHONPATH` **366 passed**; evals
**132 passed**; `VALIDATION OK`; contract check `Contracts are up to date.`; `STRUCTURE OK`.

The full `scripts/ci.ps1 -Offline` run must report every executed step `pass`, `audit`/`image`
`not_run (offline)`, and exit `0`. Its runtime is recorded but is not a target.

---

## 7. Acceptance criteria

1. `scripts/ci.ps1 -Offline` runs the documented gates in fixed order, reports `pass`/`fail`/`not_run`,
   and exits `0` only when every executed step passed.
2. Without `-Offline`, missing audit/image inputs are a failure, never a silent skip.
3. The secret scan detects seeded credentials and never prints the matched value; the current tree
   passes.
4. The audit gate fails on pnpm `high`/`critical`, any pip-audit vuln, and Trivy `HIGH`/`CRITICAL`;
   malformed or missing reports fail.
5. The lockfile check passes on the current tree and fails on a temp copy with a changed specifier.
6. The workflow is least-privilege, has no secrets, uses only refs listed in `actions.lock.json`, and
   passes the structural lint.
7. The offline test script covers every §3.7 case and exits `0`.
8. Existing baselines (§6) are unchanged; the contract check reports no drift.
9. Only allowed files changed; no dependency, lockfile, or application change; no Git write.
10. `reports/implementation/T-006.md` is complete and honest: hosted runner and real YAML parse are
    `NOT RUN` (T-006A), and no scan is reported as executed when it was not.

---

## 8. Privacy and security requirements

- CI logs and the JSON summary contain step names, statuses, counts, and codes only — never file
  contents, secret values, dependency payloads, request bodies, or environment dumps.
- Scan fixtures use obvious fake values (`SYNTHETIC_…`); no real credentials.
- No telemetry, no external evaluator, no analysis service.
- The workflow token is read-only; no `pull_request_target`; no `${{ secrets.* }}` in `run:`.
- Do not weaken the secret scan to make the tree pass; use exact-path allowlists for documented
  placeholders only.
- Threat mapping: TM-015 (untrusted data), TM-023 (cross-job), NFR-SEC-012, NFR-PRIV-008.

---

## 9. Performance

- Record total runtime for the offline pipeline; it is informational, not a target or claim.
- The fast-evaluation hook is bounded by the existing suites; no GPU, no model, no network.
- Do not add caching that could mask a stale artifact; hosted caching is a T-006A concern.

---

## 10. Environment constraints

- Windows host; PowerShell 5.1-compatible scripts (avoid `??`, ternary, `-Parallel`).
- Python only in the AI container; Node/pnpm only through the documented web commands.
- No dependency installs, image pulls, model downloads, Compose starts, or workflow execution.
- PowerShell 7 and pinned Node 22 remain unverified environment debt; the hosted runner uses Node 22
  and is `NOT RUN` here.

---

## 11. STOP conditions

Stop and report if: a new dependency or scanner install is needed; a lockfile change would be required;
the workflow cannot be expressed without inventing commit SHAs or digests; an existing gate would need
weakening; a change outside the allowed paths seems necessary; a real secret is found (do not print it);
or the task cannot be completed honestly in one session.

---

## 12. Report format

```markdown
# Implementation Report — T-006

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## Pipeline
Step order, statuses, exit codes, offline behaviour.

## Security gates
Secret scan, audit gate, image gate, lockfile check, fixture coverage.

## Workflow
Least privilege, action lock, structural lint, and what is NOT VERIFIED (hosted run, YAML parse).

## Files created or modified

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Tests
- Offline CI tests — counts
- Pipeline run — step statuses
- Regression — baselines
- Not run — reason

## Evaluation gate
- Deterministic gates: structure, contracts, web, AI, evals
- Security: secret scan, lockfile, gate fixtures
- Hosted CI: NOT RUN (T-006A)
- Performance: runtime observed only

## Privacy and security review
What the logs contain, what is redacted, and what could leak.

## Deviations

## Limitations, risks, and follow-ups
T-006A hosted activation, SHA/digest pinning, PS7/Node22 debt.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-006A and all later tasks are not authorized by this prompt.
