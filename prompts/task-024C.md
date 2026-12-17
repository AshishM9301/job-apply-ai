# T-024C — Redis Streams worker lifecycle and cleanup

Start only when `NOTES.md` records T-024C `READY` and T-024B and T-011A `VERIFIED`. Read
`AGENTS.md`, `SPEC.md` FR-JOB-002/003/004/006/007/008 and NFR-REL-001–004,
`ARCHITECTURE.md` §§7 and 15, `PRIVACY.md` §6, `THREAT_MODEL.md`, `EVALS.md`,
`DECISIONS.md` D-003/D-004/D-042/D-046, `prompts/task-024.md`, and RV-070/RV-071.

## Objective and scope

Deliver a directly testable single-worker lifecycle on the verified T-024B storage boundary.
Use synthetic input and a deterministic side-effect-free stub; no model or tool calls. The
parent T-024 still owns mounting the signed private routes, web purge transport, Compose
wiring, runtime deployment, and full-system gates.

**Allowed paths:** `services/ai/src/workers/**`, `services/ai/src/storage/**` (only storage
changes necessary for worker transitions and stream cleanup), `services/ai/tests/**` (related
worker/storage tests and integration runner), and `reports/implementation/T-024C.md`.
No route or worker deployment, web code, public API, contract/schema/config changes,
dependencies, Compose/Docker/CI changes, model integration, or planning edits.

## Acceptance

1. **Claim and execute.** Use the approved stream and consumer group, job-ID-only entries,
   configured lease/deadline and default concurrency one. Claim only an eligible queued job.
   Remove its queue slot while keeping its session active slot until terminal. Ensure no
   duplicate or stale claim can overwrite terminal state. Emit only coarse progress and typed,
   schema-valid stub results without unsupported professional claims.
2. **Cancellation, crashes and retry.** Queued cancellation reaches terminal immediately;
   running cancellation stops at a safe boundary. Reclaim stale pending work according to
   D-004 and bound delivery attempts, wait and shutdown. Terminal updates are idempotent;
   a late worker after reclaim, expiry or purge must not restore state. Acknowledge only once
   the terminal outcome is committed, or the job is confirmed gone and requires no further
   work. Handle interruptions between terminal commit, acknowledgement and deletion safely.
3. **Retention and capacity.** Atomically delete raw input and release capacity exactly once
   on the applicable terminal path; preserve the approved terminal and result TTLs and
   T-011A partial-purge semantics. Do not recreate purged data or touch a foreign binding.
   Preserve T-024B1's Redis/application privacy boundary. No job input, session binding,
   bucket ID, key or descriptor may leak through logs, errors or metrics.
4. **Bounded stream lifecycle (RV70-SUG-002).** Remove eligible acknowledged, terminal,
   expired or purged stream entries with bounded work and eventual cleanup after interruption.
   Do not trim live/unacknowledged entries needed for claims or reclaim. Verify that stream
   size stays bounded over repeated submit/complete/purge cycles while an older pending job
   remains recoverable. If this needs new key families, a retention change or a weaker
   privacy guarantee, stop and obtain a Manager decision rather than silently extending D-046.

## Verification

- Deterministic component/worker tests cover claim and state transitions, queued and running
  cancellation, stale leases, bounded retries and shutdown, duplicate delivery, terminal
  TTL/input deletion, expiry and purge races, capacity release, and redacted errors.
- Run real Redis 7.2 integration on an invocation-owned internal network with cached
  images, no published ports, persistence disabled and synthetic fixtures. Reuse the
  isolation pattern in `reports/implementation/T-024B1.md`. Test the actual consumer group,
  reclaim, pending-entry preservation, terminal/ack/cleanup interruption, concurrent purge
  and reclaim, and repeated stream cleanup. Report exact counts, commands, image identity,
  observed queue/processing times, and cleanup. Do not use the owner's Redis or replace
  this gate with a memory double.
- Run the full mounted container AI suite (416 baseline), Ruff and mypy, contract drift
  check, structure, diff check, tracked and explicit changed/new secret scans, CI fixtures
  and the offline `structure,contracts,web,secrets,lockfile` subset. Use Windows PowerShell,
  cached images and no host Python. Run CI fixtures and the offline subset sequentially.
- No browser/AI E2E, real-model benchmark or local deployment applies to this stage; all
  parent T-024 gates remain in force. Model calls, tokens and model cost must remain zero.

Write `reports/implementation/T-024C.md` with acceptance-to-evidence mapping, actual exit
codes and counts, integration commands, scope, limitations, and any `NOT RUN` reason.
Stop for the independent review and Manager gate. Do not edit statuses or start T-024.
