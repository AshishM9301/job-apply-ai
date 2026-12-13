# T-001 — Repository scaffold and guardrails

**Status:** `READY`
**Type:** Non-AI
**Dependencies:** None
**Decisions required:** None. D-023 (Git initialization/hosting) is an owner action; it does not
authorize this task to run Git commands.
**Evaluation gate:** N/A — no AI behavior is implemented.

---

## 1. Read before editing

Read these files completely before creating anything:

1. `AGENTS.md`
2. `SPEC.md` §5.7 and §6
3. `EVALS.md` §3 and §10 (directory expectations only)
4. `ARCHITECTURE.md` §4, §12.1, §15
5. `PRIVACY.md`
6. `THREAT_MODEL.md`
7. `DECISIONS.md`
8. `NOTES.md` — T-001 entry
9. `REVIEW.md` §5

If this prompt contradicts any of them, stop and report the conflict. Do not improvise.

---

## 2. Objective

Create the monorepo directory skeleton, minimal root configuration, placeholder documentation, and a
PowerShell structure-verification script. No application code, dependencies, containers, services,
CI, or secrets.

This task exists so every later task has a stable, reviewable layout and so a missing directory or a
committed secret is caught before any code is written.

---

## 3. Hard constraints

1. Do **not** install packages, create a lockfile, or run `pnpm install`/`npm install`.
2. Do **not** add application code, tests, Dockerfiles, Compose files, CI workflows, or `.env`.
3. Do **not** create or modify `.env`, `.env.*`, credentials, keys, or certificates. `.env.example`
   is also out of scope for T-001 (T-004 owns it).
4. Do **not** run `git init`, `git add`, `git commit`, `git push`, `git reset`, `git clean`, or any
   destructive Git command. Read-only `git status`, `git diff`, `git log` are allowed.
5. Do **not** edit `README.md`, `AGENTS.md`, `SPEC.md`, `EVALS.md`, `ARCHITECTURE.md`, `PRIVACY.md`,
   `THREAT_MODEL.md`, `DECISIONS.md`, `NOTES.md`, or `REVIEW.md`.
6. Do **not** create binaries, images, PDFs, or real personal data.
7. Keep every created file ASCII-only except where typography is already used in the repository.

---

## 4. Required directory tree

Create these directories (empty leaf directories get a `.gitkeep`):

```text
apps/
  web/
services/
  ai/
    src/
      api/
      graphs/
      nodes/
      tools/
      retrieval/
      models/
      schemas/
      validators/
      security/
      workers/
    tests/
    evals/
      datasets/
      evaluators/
      runners/
      suites/
      fixtures/
      judges/
      registry/
packages/
  contracts/
  encryption/
  ui/
infrastructure/
  compose/
prompts/
reports/
  implementation/
  reviews/
  benchmarks/
scripts/
```

Directory purposes:

| Path | Purpose |
|---|---|
| `apps/web` | Next.js web application (T-002) |
| `services/ai` | FastAPI control plane, worker, graphs (T-003+) |
| `services/ai/evals/datasets` | Versioned JSONL datasets and dataset cards (T-013) |
| `services/ai/evals/evaluators` | Deterministic metric evaluators (T-013A) |
| `services/ai/evals/runners` | Fast, real-model, workflow, E2E, ablation runners (T-015, T-013A–F) |
| `services/ai/evals/suites` | Component, workflow, E2E, adversarial suite definitions |
| `services/ai/evals/fixtures` | Synthetic evaluation fixtures |
| `services/ai/evals/judges` | Calibrated judge adapters (T-013E) |
| `services/ai/evals/registry` | Gate registry and baselines (T-013F) |
| `packages/contracts` | Generated schemas and cross-boundary types (T-007) |
| `packages/encryption` | Client-only vault cryptography (T-040) |
| `packages/ui` | Shared UI primitives (T-002) |
| `infrastructure/compose` | Compose overlays and deployment assets (T-005) |
| `reports/implementation` | Coder reports |
| `reports/reviews` | Tester reports |
| `reports/benchmarks` | Evaluation and benchmark reports |

Do not add extra top-level directories. Do not create `services/pdf`; server-side PDF rendering is out
of scope (D-007).

---

## 5. Required root files

Create exactly these files, with no dependencies and no secrets.

### `.gitignore`

Must cover at least:

```text
# Secrets
.env
.env.*
!.env.example
*.pem
*.key
*.pfx
*.p12
id_rsa*
# Node
node_modules/
.next/
out/
dist/
build/
coverage/
.pnpm-store/
*.tsbuildinfo
# Python
__pycache__/
*.py[cod]
.venv/
venv/
.pytest_cache/
.ruff_cache/
.mypy_cache/
# Editors / OS
.vscode/
.idea/
.DS_Store
Thumbs.db
# Logs / temp
*.log
tmp/
temp/
```

Order and comments may differ, but every pattern above must be present.

### `.editorconfig`

Set UTF-8, LF, final newline, trim trailing whitespace, 2-space indent for most files, 4-space for
Python (`*.py`), and markdown trailing-whitespace tolerance if desired.

### `.gitattributes`

Normalize text to LF (`* text=auto eol=lf`), mark common binaries, and mark `*.ps1` as CRLF-friendly
if needed for Windows. Do not add Git LFS.

### `.node-version`

Contain `22.12.0`. T-002 may update it after the web bootstrap. Do not add a floating `latest`.

### `package.json`

Minimal, no dependencies:

```json
{
  "name": "applysmart",
  "version": "0.1.0",
  "private": true,
  "description": "ApplySmart monorepo scaffold",
  "scripts": {
    "verify:structure": "powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1"
  }
}
```

Do not add `packageManager`, `workspaces`, dependencies, or devDependencies. T-002 owns pinning.

### `pnpm-workspace.yaml`

Include only `apps/*` and `packages/*`. Do **not** include `services/*`, because `services/ai` is a
Python service, not a pnpm package.

### `tsconfig.base.json`

A strict base with no project references and no dependencies. Include at minimum:
`target ES2022`, `lib` including DOM, `module ESNext`, `moduleResolution Bundler`, `strict true`,
`noUncheckedIndexedAccess true`, `noImplicitOverride true`, `forceConsistentCasingInFileNames true`,
`esModuleInterop true`, `skipLibCheck true`, `resolveJsonModule true`, `isolatedModules true`,
`noEmit true`. Do not add `paths` for packages that do not exist yet.

---

## 6. Required `scripts/verify-structure.ps1`

A PowerShell script (compatible with Windows PowerShell 5.1 and PowerShell 7) that:

1. Accepts `-Root <path>` and defaults to the repository root (`Split-Path -Parent $PSScriptRoot`).
2. Resolves the root and fails clearly if it does not exist.
3. Checks every required directory from §4; reports each missing path.
4. Checks every required root file from §5; reports each missing file.
5. Checks that each empty leaf directory contains `.gitkeep` or a real file.
6. Validates `.gitignore` contains all required patterns: `.env`, `.env.*`, `!.env.example`,
   `node_modules/`, `.next/`, `__pycache__/`, `.venv/`, `coverage/`.
7. Fails if any of these exists anywhere under the root: `.env`, a non-`.env.example` `.env.*`,
   `*.pem`, `*.key`, `*.pfx`, `*.p12`, `id_rsa*`. Do **not** read the contents of `.env` files; only
   test existence.
8. Fails if `node_modules`, `.venv`, `__pycache__`, or `.next` exists under the root (clean scaffold).
9. Scans created text files for private-key markers (`BEGIN PRIVATE KEY`, `BEGIN RSA PRIVATE KEY`,
   `BEGIN OPENSSH PRIVATE KEY`) and fails if found. Do not scan ignored directories.
10. Prints a concise summary: checked paths, failures, and `STRUCTURE OK` on success.
11. Exits `0` on success and `1` on any failure. It must not modify the repository.
12. Is idempotent: running it twice produces the same result.

Do not have the script delete, move, or create files. It is a verifier only.

---

## 7. Placeholder documentation

Create short `README.md` placeholders (3–8 lines each) in:

- `apps/web/README.md`
- `services/ai/README.md`
- `packages/contracts/README.md`
- `packages/encryption/README.md`
- `packages/ui/README.md`
- `infrastructure/README.md`

Each placeholder states the directory's purpose, its owning task, and that it is intentionally empty.
Do not document features that do not exist. Do not add badges, links to external services, or
licensing claims.

Do not add a placeholder `README.md` to `reports/`, `prompts/`, or `scripts/`; `.gitkeep` is enough
for empty directories.

---

## 8. Numbered steps

1. Run `git status --short` (read-only) and record the result. The planning documents are currently
   untracked; that is expected. Any other unexpected change means stop and report.
2. Confirm the planning documents in §1 exist and are readable.
3. Create the directory tree from §4.
4. Add `.gitkeep` to each empty leaf directory.
5. Create the root files from §5 with the specified content.
6. Create the placeholder `README.md` files from §7.
7. Create `scripts/verify-structure.ps1` per §6.
8. Run the script twice against the repository root.
9. Run the negative test: create a temporary empty directory under the system temp path, run the
   script with `-Root` pointing to it, confirm exit code `1`, then remove the temporary directory.
10. Run a secret-marker scan limited to created files.
11. Write `reports/implementation/T-001.md`.
12. Stop. Do not start T-002.

---

## 9. Tests and commands

Run from the repository root in PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1
```

Expected: `STRUCTURE OK`, exit code `0`, both times.

Negative test:

```powershell
$tmp = Join-Path $env:TEMP ("applysmart-empty-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $tmp | Out-Null
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1 -Root $tmp
$code = $LASTEXITCODE
Remove-Item -Recurse -Force $tmp
if ($code -ne 1) { throw "Expected exit code 1, got $code" }
```

Secret-marker scan:

```powershell
Get-ChildItem -Recurse -File -Include *.md,*.json,*.yaml,*.yml,*.ps1,*.ts,*.tsx |
  Where-Object { $_.FullName -notmatch '\\node_modules\\|\\.git\\' } |
  Select-String -Pattern 'BEGIN (RSA |OPENSSH )?PRIVATE KEY'
```

Expected: no matches.

Existence checks (must print nothing):

```powershell
Get-ChildItem -Recurse -Force -File -Filter .env
Get-ChildItem -Recurse -Force -File -Include *.pem,*.key,*.pfx,*.p12
```

If either command prints a path, stop and report it. Do not open the file.

---

## 10. Acceptance criteria

1. The directory tree in §4 exists exactly, with no extra top-level directories.
2. Every root file in §5 exists, is valid UTF-8 text, and contains no dependency or secret.
3. `.gitignore` contains every required secret/dependency/OS pattern.
4. `pnpm-workspace.yaml` includes `apps/*` and `packages/*` only.
5. `scripts/verify-structure.ps1` passes twice on the repository root and is idempotent.
6. The script fails with exit code `1` when pointed at an empty temporary root.
7. The script detects a missing required directory (verified by the negative test) and reports it.
8. No `.env`, credential, private key, binary, or real personal data exists.
9. No application code, dependency, lockfile, Dockerfile, Compose file, or CI workflow was added.
10. No planning document or `README.md` was modified.
11. `reports/implementation/T-001.md` is complete and honest.

---

## 11. Privacy and security

- No user or personal data is handled.
- `.gitignore` is a secret-leak control; it must be correct before any code is added.
- The verifier must not read `.env` contents; existence checks are sufficient.
- No network access, telemetry, or external service is used.
- No secrets are created, requested, printed, or committed.

Threats addressed: accidental secret commit, accidental environment file commit, structural drift,
untracked generated artifacts.

---

## 12. STOP conditions

Stop and report to the Manager if:

- A required directory or file already exists with unexpected content.
- `git status` shows unexpected changes.
- Creating the scaffold requires a dependency, package install, or network access.
- A secret, `.env` file, credential, or private key is found. Do not open or copy it.
- The planning documents contradict this prompt.
- The verification script cannot be made to pass without weakening a check.
- The task cannot be completed in one session without leaving placeholder behavior.

Do not guess. Report the blocker, evidence, options, and the decision needed.

---

## 13. Report

Write `reports/implementation/T-001.md`:

```markdown
# Implementation Report — T-001

## Status
IMPLEMENTED | BLOCKED

## Summary
What was created and why, in 3–6 sentences.

## Files created
- path — purpose

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
- [ ] AC-2 — evidence
...

## Tests
- Structure check (run 1) — pass/fail
- Structure check (run 2) — pass/fail
- Negative empty-root check — pass/fail, exit code
- Secret-marker scan — pass/fail
- `.env`/key existence scan — pass/fail

## Evaluation gate
N/A — no AI behavior. No evaluation result is claimed.

## Privacy and security review
Confirm no data, secrets, keys, or `.env` files were created or read.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
Known gaps and recommended next tasks. Do not start them.

## Recommended next status
IMPLEMENTED or BLOCKED. Do not write VERIFIED.
```

Then stop. T-002 is a separate task and is not authorized by this prompt.
