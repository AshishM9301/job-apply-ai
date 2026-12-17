# T-027 — Job cleanup lifecycle verification

Start only when `NOTES.md` records T-027 `READY` and T-011, T-024, and T-025
`VERIFIED`. Read `AGENTS.md`, the referenced implementation and review reports, `SPEC.md`
(FR-JOB-007 and NFR-PRIV-005–007), `PRIVACY.md` §§6–7, `ARCHITECTURE.md` §§5–7,
`THREAT_MODEL.md`, `EVALS.md`, and D-046.

## Scope and acceptance

Allowed paths: `services/ai/tests/**`, related `apps/web/**` tests, narrowly scoped
cleanup instrumentation in `services/ai/src/storage/**` and `services/ai/src/workers/**`
if needed, and `reports/implementation/T-027.md`. Reuse existing cleanup and test
entry points. No dependencies, schema or retention changes, public API changes, real
workflows, infrastructure changes, or T-028 UI. If a required assertion exposes a
defect that needs a lifecycle or contract change, report it and stop for a fix task.

1. **Deterministic lifecycle matrix.** Cover success, failure, queued/running cancel,
   expiry, purge, orphan/partial cleanup and recovery after interrupted work. Prove
   terminal raw-input deletion, configured retention of metadata/results/idempotency,
   and expiry of all job-scoped data. Cover repeat cleanup and bounded traversal. Make
   assertions on keys, TTL bounds and counts with an injected clock where supported.
2. **Real Redis workflow.** Extend existing integration coverage for worker stop and
   restart, retained/abandoned claims, purge before and after terminal state, and cleanup
   beyond the first page. Use synthetic fixtures, cached images, an invocation-owned
   internal network with no published ports, persistence disabled, and a read-only source
   mount. Record resource teardown. Keep the existing offline deterministic suite separate.
3. **Web and privacy checks.** Confirm acknowledged purge removes job/session/admission/
   idempotency state and denies subsequent access; bounded quota counters may remain only
   through the approved window. Inject a purge failure and prove the original response is
   `partial` with the existing hint and invalidation. Do not treat a fresh browser request
   after cookie clearing as a retry of the old purge. The durable partial-purge retry
   design is a separate Manager decision and outside this task. Use fixed metric labels
   and counts only; do not report raw input, credentials, cookies, or identifiers.
4. **Timing and evaluation.** Record attempts, misses, observed cleanup lag against the
   configured interval/eligible time, and run-to-run variance or sample limitations for
   each applicable path. Use deterministic bounds for pass/fail and report real-Redis
   observations separately. Component and cleanup workflow checks must all pass; include
   the existing T-025 public web-to-worker mock result-and-purge workflow as E2E regression.
   Set session-daily limit 2 only on the isolated web fixture for that runner. Zero model
   calls, tokens, and inference cost; AI quality and native Ollama are N/A.

## Verification and handoff

Run the containerized AI suite (444 baseline), Ruff/mypy, existing plus new isolated Redis
matrix, web unit/typecheck/lint, contract drift, structure, diff and tracked/explicit scans,
CI fixtures and offline subset. Preserve the T-025 browser gate if browser-facing tests
change (ten complete runs starting cold, separate external artifact paths, final build).
No deployment for test-only evidence; if instrumentation changes shipped behavior, stop
for Manager deployment review. No owner-stack mutation is needed to verify cleanup.

Write `reports/implementation/T-027.md` in the `AGENTS.md` format with the matrix, exact
commands, sample sizes/lag, isolation and cleanup proof, and any `NOT RUN` reason.
Stop after the report for independent review. Do not edit planning files, statuses, or
start T-028.
