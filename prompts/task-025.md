# T-025 — Public job procedures and polling

Start only when `NOTES.md` records T-025 `READY` and T-024 `VERIFIED`. Read `AGENTS.md`,
`SPEC.md` FR-JOB-001–010, `ARCHITECTURE.md` §§5–7, `PRIVACY.md` §6, `THREAT_MODEL.md`,
`EVALS.md`, and decisions D-003/D-042/D-046. Use the verified private client in
`apps/web/src/server/ai/**`, the T-010 rate limiter, and T-024's binding and staging flow.

## Scope

Implement public tRPC `job.create/status/result/cancel` and a reusable client polling hook
for the deterministic stub. T-028/T-029 own UI and real tool input. No `job.list`, new
page, real inference, workflow or server-side plaintext persistence is authorized.

Allowed paths: `apps/web/src/server/jobs/**`, `apps/web/src/features/jobs/**`,
`apps/web/src/server/trpc/**` (job registration, shared mutation guard, and safe error
mapping), `apps/web/src/app/api/trpc/**` (safe HTTP retry metadata only),
`apps/web/src/server/ai/**` (use existing signed transport adapters), and related web tests;
`reports/implementation/T-025.md`. No AI service, Compose, dependencies, generated
contract changes, planning edits, or unrelated UI changes. If the approved private envelope
cannot support the stub workflow without a schema change, stop and escalate.

## Acceptance

1. **Session and admission.** Validate input using Zod before staging, accepting only
   bounded stub-safe input at this stage. Use the T-024 signed admission path and T-010
   request-window guard. Derive the session binding and IP bucket on the server. Hash the
   exact accepted input and tool deterministically; stage with a validated idempotency key.
   Reject unsupported inputs explicitly; do not silently discard user content. The control
   plane alone charges daily quotas. Exact retries must return the same job without a second
   charge. Return only approved public fields and authoritative expiry (§6.2); if an extra
   status read is needed after admission, retries after a lost response must remain idempotent.
2. **Public boundary.** Enforce an active anonymous session and ownership. Share same-origin
   mutation middleware across existing session mutations and new cookie-bearing job mutations
   (RV41-SUG-003); retain existing origin/CSRF and rate protections. Status/result reads are
   non-mutating. Return uniform safe `NOT_FOUND` for foreign, missing, or expired jobs;
   return results only in the applicable terminal state. Never return or log a cookie,
   session binding, admission handle, bucket ID, raw input, driver text, internal URL, or
   credentials. Verify status and cancellation mappings and cancellation races.
3. **Errors and retry.** Map control-plane errors to stable safe public codes, keeping
   `TOO_MANY_REQUESTS`/429 and bounded `retryAfterSeconds`/`Retry-After`, and map session or
   rate-limit store outages to a retryable typed response (RV41-SUG-002). Preserve an
   independent readiness/health path. Ensure the cancel policy and active-slot release match
   the verified runtime; test concurrent admissions and no charge on replay/rejection.
4. **Polling.** Use bounded backoff from 1 to 3 seconds, honor authoritative retry hints,
   and stop on terminal state, expiry, cancellation/unmount, or caller/session change.
   Ensure late in-flight responses do not restore state or restart polling. Record actual
   request counts from deterministic fake-clock tests; no model calls, tokens or model cost.

## Gates and handoff

- Cover invalid/oversize input, wrong/expired session, origin checks, ownership, exhaustive
  status/result/cancel mapping, retry metadata, outages, privacy sentinels, and duplicate/
  concurrent admission. Include an isolated real-Redis web-to-signed-AI workflow with the
  stub: anonymous session, create, poll/result, cancel, same-key retry, rate-limit response,
  and purge. Use only cached images, a portless internal network and synthetic fixtures;
  keep deterministic CI offline. Real model and AI quality E2E do not apply.
- Run five consecutive web unit suites (252 baseline), web typecheck/lint/build, ten
  consecutive Chromium suites (28 baseline, separate external artifact dirs), and a final
  web build. Run unchanged container AI tests (444 baseline), Ruff/mypy, contract drift,
  encryption, structure, diff, tracked/explicit secret scans, CI fixtures and offline CI.
  Use the same cached Docker and PowerShell conventions as T-024.
- If green, use current Mode A cached images and rebuild/redeploy affected web only. Leave
  AI, worker, Redis and operator credentials unchanged. Verify health, restart counts and
  loopback-only publishing, signed stub behavior with authorized synthetic evidence, and
  give owner smoke instructions for `/intake` and `/vault`; the public UI is a later task.

Write `reports/implementation/T-025.md` with exact commands/results/counts, request budget
evidence, failures and `NOT RUN` reasons. Stop on unresolved contract, scope or security
issues. Stop after the report for independent review; do not set task statuses or start T-026.
