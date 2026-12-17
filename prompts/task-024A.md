# T-024A — Internal job contracts and bounded configuration

**Status:** `READY`. Verify T-004, T-007, T-008, T-009, T-010 and T-011 are `VERIFIED` in
`NOTES.md`. Read `AGENTS.md`, `SPEC.md` FR-JOB-001–010, `EVALS.md`, `PRIVACY.md` §6,
`ARCHITECTURE.md` §§6.3 and 7, `DECISIONS.md` D-003/D-004/D-042/D-046 (including its sequencing
amendment), and the integrated acceptance requirements in `prompts/task-024.md`. This prompt
authorizes only the contract and configuration work.

## Allowed paths

- `services/ai/src/schemas/jobs.py` and `services/ai/src/schemas/export.py`
- `services/ai/src/config/settings.py` and `.env.example` (job config only)
- `services/ai/tests/**` (job contract and config tests only)
- `packages/contracts/schemas/contracts.schema.json`, `packages/contracts/src/generated/**`,
  and relevant contract tests under `packages/contracts/**`
- `reports/implementation/T-024A.md`

The working tree already contains a partial edit to `services/ai/src/config/settings.py` from
the previous attempt. Review it as unverified input. Preserve unrelated work and incorporate or
correct only its T-024 settings within this scope. Do not clean or reset the tree.

## Acceptance

1. Define the versioned private job envelopes needed by the signed routes in `ARCHITECTURE.md`
   §6.3 for submission, status/result, cancellation, and purge. Reuse existing `JobCreated`,
   `JobStatus` and error/result schemas. Prefer additive types over altering existing contracts.
   Use the Pydantic→JSON Schema→TypeScript/Zod pipeline. Validate supported state values, bounded
   IDs, idempotency keys, allowed tools, and the opaque admission handle. Keep ownership in the
   signed path/body per D-046. No forwarding metadata, raw IPs, bucket IDs or credentials in any
   envelope; handles appear only where needed in the internal submission contract. No route mounting.
2. Validate active-job cap (default 2), queue cap (default 16), and worker lease seconds (initial
   default 30, bounded to 1–600 seconds and by the effective job deadline). Reuse the existing
   active-cap variable and parser constraints; keep configured count fields positive bounded
   integers, not duration strings, with queue cap at most 10,000. Reuse approved setting names
   from the draft for queue and lease; document placeholders/defaults in `.env.example`.
   Preserve existing deadlines, retention, redaction and safe summaries. Lease expiration is not
   a new job or payload retention period.
3. Test valid/invalid envelopes, pre-existing contract compatibility and generated-schema parity.
   Test config defaults, overrides, integer coercion rejection, zero/negative/oversized values,
   lease/deadline interaction, and value-free error output. Use only synthetic data. Do not
   implement admission, Redis commands, lifecycle logic, public RPC, worker/Compose wiring or
   inference. The integrated T-024 gate continues to require all of those pieces and their evidence.

## Verification and handoff

- Use the cached AI test image and container-only Pytest, Ruff and mypy, following
  `prompts/task-018.md`. Run existing AI tests plus the new cases. Build the cached AI test
  target from the current source for schema generation, as documented by
  `scripts/generate-contracts.ps1`; fail and report a missing cache rather than fetching dependencies.
  Run generation and `-Check`, and `pnpm --filter @applysmart/contracts build`, `typecheck` and
  `test`. Run `git diff --check`, `scripts/verify-structure.ps1`, and tree plus explicit changed/new
  file secret scans, including new artifacts. Where the explicit scan reports an existing
  `.env.example` placeholder, follow `prompts/fix-T-010-01.md`'s unchanged-line and changed-line
  verification procedure.
- Record actual commands, exit codes, regression counts and any `NOT RUN` reason in
  `reports/implementation/T-024A.md`. This is a component gate; live Redis, deployed workflow,
  browser E2E, model quality and inference cost gates are inapplicable to this isolated stage.
  No deployment: no runtime entry point consumes these job settings or new envelopes yet.
- Stop after the report. Independent review and a Manager decision precede T-024B. Do not edit
  planning files, set statuses, start the next task or change public behavior.
