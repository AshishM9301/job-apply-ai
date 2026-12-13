# T-007 — Contract pipeline (Pydantic → JSON Schema → Zod/TypeScript)

**Status:** `READY`
**Type:** Non-AI foundation
**Dependencies:** T-002 (`VERIFIED`), T-003 (`VERIFIED`)
**Decisions required:** None. D-006 is accepted.
**Evaluation gate:** N/A — no AI behavior.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §4.2 (FR-JOB-009), §5.2 (NFR-SEC-008), §5.7 (NFR-DEV-003), §6
3. `ARCHITECTURE.md` §6 (contracts, job envelope, error taxonomy), §4 (boundaries), §12 (evaluation isolation)
4. `PRIVACY.md` §6.4
5. `THREAT_MODEL.md` §5.2, §5.3
6. `DECISIONS.md` D-006, D-012, D-024
7. `NOTES.md` T-007
8. `REVIEW.md` §5
9. `reports/reviews/RV-004.md`, `RV-007.md`, `RV-010.md`, `RV-011.md`

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Establish the single-source-of-truth contract pipeline:

- Pydantic v2 models are the canonical definitions.
- JSON Schema is exported deterministically.
- Zod schemas and TypeScript types are generated from that JSON Schema into
  `packages/contracts`.
- Both services validate against the same fixtures.
- A drift check fails when generated artifacts do not match the source.
- The pipeline is orchestrated from a PowerShell script, with no host Python.

Also define the first cross-boundary models: the base error envelope and job status envelope.

---

## 3. Hard constraints

1. Do not hand-edit generated files. They carry a header and are regenerated.
2. Do not run Python on the host. Generation and Python tests run in the AI container.
3. Do not add secrets or `.env` files. Fixtures are synthetic.
4. Do not edit planning documents or `prompts/`.
5. Do not run Git write commands. `git diff --exit-code` is read-only and allowed.
6. Do not add a dependency beyond those authorized in §5.
7. Do not implement tool-specific resume/JD/evidence schemas (T-019/T-021/T-022) or job endpoints.
8. Do not weaken a test to make generation pass.

---

## 4. Allowed paths

```text
services/ai/src/schemas/**
services/ai/tests/**
packages/contracts/**
scripts/generate-contracts.ps1
scripts/generate-contracts.mjs
package.json
pnpm-lock.yaml
```

Nothing else. Do not modify `apps/web/**`, `services/ai/src/api/**`, `services/ai/src/config/**`,
`scripts/verify-structure.ps1`, manifests other than the root `package.json`, or planning documents.

---

## 5. Authorized dependencies

Manager authorization (2026-12-13):

- `zod` in `packages/contracts/package.json`, exact version matching `apps/web` (`4.6.7`).
- One pinned JSON-Schema-to-Zod converter as a root devDependency (`json-schema-to-zod` preferred). If it is incompatible with Zod 4 or cannot resolve `$ref`/`$defs`, stop and report the incompatibility with evidence; do not add a second converter or hand-roll a generator without approval.
- `typescript`, `vitest`, and `@types/node` in `packages/contracts` only if needed to compile and test the generated artifacts. Prefer reusing workspace versions where pnpm allows.

Network access is authorized only to the npm registry for these packages. No other host.

---

## 6. Required implementation

### 6.1 Canonical Pydantic models

`services/ai/src/schemas/`:

- `base.py`:
  - `ContractModel(BaseModel)` with `model_config = ConfigDict(extra="forbid", populate_by_name=True)`.
  - A `schemaVersion: Literal[...]` convention documented in a docstring.
- `errors.py`:
  - `ErrorCode` enum with the MVP codes from `ARCHITECTURE.md` §6.5 (at minimum `E_VALIDATION`, `E_NOT_FOUND`, `E_RATE_LIMITED`, `E_TIMEOUT`, `E_SCHEMA_INVALID`, `E_INFERENCE_UNAVAILABLE`, `E_INTERNAL`).
  - `ErrorBody`: `code`, `message`, `requestId` (optional).
  - `ErrorResponse`: `error`.
- `jobs.py`:
  - `JobState` enum: `queued`, `running`, `succeeded`, `failed`, `cancelled`, `expired`.
  - `JobStatus`: `schemaVersion`, `jobId`, `tool`, `state`, `progress` (0–100), `phase` (optional), `createdAt`, `updatedAt`, `expiresAt` (optional), `error` (optional `ErrorBody`), `warnings` (list, default empty).
  - `JobCreated`: `schemaVersion`, `jobId`, `state`, `createdAt`.
- `__init__.py` exporting the models.
- `export.py` (or `__main__.py`): prints a deterministic JSON Schema bundle to stdout and nothing else. Errors go to stderr with a non-zero exit.

Rules:

- Field names are camelCase on the wire (use `alias_generator=to_camel` or explicit aliases) and documented.
- Dates are ISO-8601 UTC strings in JSON Schema (`datetime` with `AwareDatetime`).
- Every top-level contract has `schemaVersion` as a literal string (start at `"1.0.0"`).
- No `Any` fields in the base envelope. Optional means `| None` with a default.

### 6.2 Generation pipeline

`scripts/generate-contracts.ps1` (PowerShell 5.1+):

1. `docker run --rm applysmart-ai:test python -m schemas.export` captures the JSON Schema bundle.
2. Fails if the container exits non-zero, printing stderr only.
3. Writes `packages/contracts/schemas/contracts.schema.json` (stable key order, LF, final newline).
4. Runs `node scripts/generate-contracts.mjs`.
5. Supports `-Check`:
   - regenerate into a temporary directory,
   - byte-compare the JSON Schema and generated TypeScript with the committed files,
   - exit 1 listing the differing files,
   - never overwrite the committed files.

`scripts/generate-contracts.mjs`:

- Reads the bundle.
- For each `$defs` entry in sorted order, converts it to a Zod schema.
- Emits `packages/contracts/src/generated/index.ts` with:
  - a header: `// AUTO-GENERATED by scripts/generate-contracts.ps1. Do not edit.`,
  - the source schema hash and generation command,
  - one exported `const <Name>Schema = ...` per model,
  - `export type <Name> = z.infer<typeof <Name>Schema>;`.
- Deterministic output: sorted models, sorted imports, stable formatting (use a fixed formatter or emit deterministic text directly).
- `--check` compares in memory and exits 1 on any difference.

### 6.3 Contracts package

`packages/contracts/`:

- `package.json`: name `@applysmart/contracts`, private, `zod` dependency, `build`, `typecheck`, `test` scripts.
- `tsconfig.json` extending the root base.
- `vitest.config.ts`.
- `src/index.ts` re-exporting generated contracts.
- `fixtures/`: shared synthetic JSON fixtures (`valid/` and `invalid/`), used by both the Python and TS tests.
- `tests/contracts.test.ts`: valid fixtures parse; invalid fixtures (unknown field, bad enum, wrong type) are rejected.
- `README.md`: versioning policy (semver: breaking → major, additive → minor, editorial → patch), regeneration command, drift-check command, "never hand-edit" rule, and the camelCase/ISO-8601 conventions.

### 6.4 Both-sides validation

- A Python test (`services/ai/tests/test_contracts.py`) loads the same fixtures and validates with the Pydantic models.
- The TS test validates the same fixtures with the generated Zod schemas.
- A fixture that is valid must be valid on both sides; an invalid one must be rejected on both sides. Keep the fixture names identical.

### 6.5 Drift check

- `scripts/generate-contracts.ps1 -Check` exits 0 on a clean tree and 1 after a manual edit of a generated file.
- Prove this in the report: run `-Check`, manually modify a generated file (then restore it), run `-Check` again and show exit 1. Restoring means regenerating, not editing by hand.
- T-006 will wire this into CI; provide the command in the README.

---

## 7. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Create the Pydantic base, error, and job models plus the export module.
4. Build the AI test image and verify the export prints valid JSON only.
5. Create the contracts package and add authorized dependencies.
6. Implement the Node converter and the PowerShell orchestrator, including `-Check`.
7. Generate the artifacts.
8. Add fixtures and both-sides tests.
9. Run the full command set (§8).
10. Prove the drift check fails after a manual edit, then regenerate.
11. `pnpm run verify:structure` and `git status --short` again.
12. Write `reports/implementation/T-007.md`.
13. Stop. Do not start T-008 or T-013.

---

## 8. Tests and commands

```powershell
pnpm install --frozen-lockfile
pnpm run verify:structure

docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
docker run --rm applysmart-ai:test
docker run --rm applysmart-ai:test sh -c ".venv/bin/ruff check .; .venv/bin/mypy"

powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
pnpm --filter @applysmart/contracts test
pnpm --filter @applysmart/contracts typecheck
pnpm --filter @applysmart/contracts build
```

Required evidence:

- Generation run twice produces byte-identical output (compare hashes).
- `-Check` exits 0 before the edit and 1 after a manual edit; regenerate restores 0.
- Valid fixtures parse on both sides; invalid fixtures are rejected on both sides.
- Unknown fields are rejected by Pydantic and Zod.
- Generated files contain the header and a schema hash.
- No host Python was used.

---

## 9. Acceptance criteria

1. Pydantic is the single source of truth; generated files are never hand-edited.
2. JSON Schema export is deterministic and contains every base model.
3. Generated Zod schemas and inferred TypeScript types compile.
4. Valid fixtures pass on both sides; invalid fixtures fail on both sides.
5. Unknown fields and invalid enums are rejected on both sides.
6. The drift check detects a manual edit and passes on a clean tree.
7. Generation is reproducible (identical hashes across runs).
8. Existing AI tests (57), web tests (48), lint/typecheck/build still pass.
9. `pnpm run verify:structure` passes.
10. Only allowed paths changed; no Git write command ran.
11. `reports/implementation/T-007.md` is complete and honest.

---

## 10. Privacy and security requirements

- Fixtures are synthetic; no real personal data, resumes, or secrets.
- Error envelopes carry no stack traces, hostnames, or internal paths.
- Generated artifacts are deterministic and reviewed; no postinstall scripts from untrusted packages.
- Dependencies are exact-pinned; lockfile updated.
- No network access from contracts code at runtime.
- No `.env` file is created or read.

Threats touched: TM-011 (schema/size validation), TM-031/TM-036 (supply chain).

---

## 11. Performance and evaluation

- **Evaluation gate:** N/A. No AI behavior, model, prompt, or dataset.
- No performance claim. Record generation duration for information.

---

## 12. STOP conditions

Stop and report if:

- The chosen converter cannot handle `$ref`/`$defs` or Zod 4.
- A dependency beyond §5 is required.
- Host Python would be required.
- Docker is unavailable (report Python-side checks `NOT RUN`).
- The generated output is not deterministic and cannot be made so.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- A secret or `.env` file is encountered. Do not open it.

Report the blocker, evidence, options, and the decision needed.

---

## 13. Report format

Write `reports/implementation/T-007.md`:

```markdown
# Implementation Report - T-007

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Dependencies added
- package, exact version, why authorized

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Python (container) - pass/fail, counts
- Contracts (Vitest) - pass/fail, counts
- Generation determinism - pass/fail, hashes
- Drift check - pass/fail (0 before edit, 1 after, 0 after regenerate)
- Structure verifier - pass/fail

## Evaluation gate
N/A - non-AI task. No evaluation result is claimed.

## Privacy and security review
Fixture provenance, no secrets, no host Python, dependency pinning.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-008 and T-013 are separate tasks and are not authorized by this prompt.
