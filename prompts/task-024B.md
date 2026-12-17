# T-024B — Atomic job admission and server-only staging

Start only when T-024B is `READY` and T-024A, T-010, and T-011A are `VERIFIED` in `NOTES.md`.
Read `AGENTS.md`, `DECISIONS.md` D-003/D-004/D-042/D-046, `ARCHITECTURE.md` §§5–7,
`PRIVACY.md` §6, `THREAT_MODEL.md`, `SPEC.md` FR-JOB-001/005/007/008, `EVALS.md`, and
`prompts/task-024.md`. Reuse the verified T-024A private envelopes/configuration, T-010 rate-limit
rules and key validation, and T-011/T-011A key, TTL and purge helpers.

## Scope and allowed paths

- `apps/web/src/server/rate-limit/**` (server-only staging and related tests).
- `services/ai/src/storage/**` and `services/ai/tests/**` (job admission/storage tests only).
- `reports/implementation/T-024B.md`.

Deliver the staging and admission storage interface consumed by T-024C and T-024. No route
mounting, web job procedure, worker loop, signed purge transport, deployment, container or CI
configuration changes, schema changes, dependencies, or planning edits. T-024C owns worker
execution and terminal transitions. T-024 still owns the integrated API and deployment gates.

## Required behavior

1. **Web staging.** For an authenticated, valid session binding, stage T-010's session/IP/global
   daily rules with a CSPRNG one-use handle conforming to the verified internal contract. Bind the
   descriptor to the exact canonical tool/input digest, client idempotency key, and session. It
   expires at the earliest of 60 seconds or the applicable window end; purge must invalidate it.
   Staging does not charge a counter. Keep rule keys inside private Redis and the web process;
   only the opaque handle and permitted submission fields reach the caller. No raw IP, forwarding
   metadata, browser token, or job input belongs in the descriptor. Reuse validated ingress;
   the current unverified adapter still uses the unknown bucket.
2. **One admission operation.** Within Redis, check binding, descriptor, idempotency and all
   limits; accept exactly one new job by consuming the handle, charging daily counters, creating
   TTL-bound records/indices, and appending the job ID to the existing planned stream. Same key
   and same canonical request returns the unexpired existing job to its owner without a second
   charge; same key with changed request is rejected. Count live queued/running jobs for the
   active cap and live queued jobs for queue depth independently. Reuse approved caps/deadlines
   and return a bounded lifecycle-based retry hint for active/queue rejection (RV66-SUG-001).
   A rejected or failed admission must neither charge nor leave job or stream state. Do not
   assume Redis scripts roll back runtime errors: prove the write path is safe across the
   repository's supported failure cases, including wrong-type data and a lost success response.
3. **Privacy and lifecycle coordination.** Keep any existing approved job input separate from
   admission descriptors and stream records, with the approved hard TTL. No bucket identifier
   or descriptor contents may be returned by Redis to the AI application. Do not leak handles,
   digests, binding IDs, input, Redis internals, or keys in errors, logs, or metrics. Define the
   bounded storage interface for T-024C to release capacity on claim/terminal/expiry/purge, and
   verify purge versus staging/admission cannot resurrect work or reuse a stale handle. Preserve
   T-011A's partial purge semantics and bounded scans. If D-046's guarantees require an
   unauthorized schema, retention, or service change, report the blocker before implementing it.

## Gates and handoff

- Deterministic tests: descriptor TTL and exact binding, session/IP/global rule reuse and no
  staging charge, quota reset at the existing window boundary, exact replay and input conflict,
  active/queue rejection, concurrent admission at capacity, expired/missing/mismatched handle,
  storage outage and purge race, fail-closed no-write cases, and synthetic privacy sentinels.
- Independently reproducible live integration: execute the real staging/admission operation
  with synthetic cases on an isolated local **cached Redis 7.2** instance. Do not publish a port,
  use the owner's Redis, enable persistence, or pull images. Use an isolated internal network
  for the test clients, bounded TTLs, and clean up only resources created by this invocation.
  Exercise both accepted and rejected writes, concurrent submissions, exact counter/queue
  state, idempotent retry, expiry, and purge. Report actual command, Redis version, sample
  counts and outcomes. A mock may support deterministic CI but cannot replace this integration.
- Run five consecutive web unit runs (226 baseline), web typecheck/lint/build, and the full
  container AI suite (402 baseline), Ruff and mypy. Run contract drift check, structure,
  `git diff --check`, tracked and explicit changed/new secret scans, CI fixtures, and the
  `structure,contracts,web,secrets,lockfile` offline subset; run CI fixtures and offline CI
  sequentially. Use the documented Windows PowerShell and cached-image patterns in
  `prompts/fix-T-024A-01.md` and `prompts/task-024.md`. No host Python or dependency fetches.
- No browser or AI E2E gate is added here: no deployed or UI entry point consumes the interface.
  The parent T-024 mandatory gate is unchanged. Model calls and tokens must remain zero.

Write `reports/implementation/T-024B.md` with exact commands, image identities, results, counts,
acceptance mapping, and any `NOT RUN` reason. Include the verified storage interface and ownership
semantics for T-024C/T-024. Stop after the report for independent review; do not change statuses,
deploy, alter planning documents, or start T-024C.
