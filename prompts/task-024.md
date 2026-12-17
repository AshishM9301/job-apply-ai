# T-024 — Private async job API, Redis Streams, and worker skeleton

Start only when `NOTES.md` records T-024 `READY` and T-008, T-009, T-010, and T-011 are `VERIFIED`.
T-024A, T-024B and T-024C must also be `VERIFIED`. Under the D-046 sequencing amendment,
the contracts/configuration, atomic staging/admission, and Streams worker core are delivered by those
tasks. Reuse their verified components; the requirements below are the integrated acceptance
contract. This task owns route mounting, real web session purge, observability, Docker wiring and
the full end-to-end runtime and deployment gates. Preserve T-024C1's bounded stream cleanup and
reclaim continuation; keep the verified storage/worker instances appropriately scoped across
processing iterations.
Use the verified T-004/T-005/T-007/T-011A/T-012/T-014A foundations. Implement exactly this task.

**Requirements:** FR-JOB-001–010 as applicable to the private lifecycle, FR-SES-005, NFR-SEC-004/007,
NFR-PRIV-005/006/007/008, NFR-REL-001–004. **Decisions:** D-003, D-004, D-040, D-042, D-046.
Read `AGENTS.md`, `NOTES.md` T-024/T-025, `ARCHITECTURE.md` §§5/7/15/16, `PRIVACY.md` §6,
`THREAT_MODEL.md`, `SPEC.md`, `EVALS.md`, and the decisions before editing. Read the T-010/T-010A
implementation reports and the carried review findings referenced below.

## Objective

Build the authenticated internal submit, status, result, cancel, and session-purge paths and a
single deterministic worker. A new job must return queued promptly and proceed through Redis
Streams to a typed terminal state and cleanup. No browser job procedures, UI, real inference,
LangGraph, tool-specific features, or evidence-generation logic are included.

## Allowed paths

- `services/ai/src/{api,workers,storage,security,schemas,observability}/**` and `services/ai/tests/**`
- `services/ai/src/config/settings.py` (job settings only) and `packages/contracts/**` (internal
  job schema exports and associated tests only)
- `apps/web/src/server/{ai,session,rate-limit}/**` and `apps/web/src/server/trpc/init.ts` for the
  private signer, D-046 staging, and real session purge wiring; related server tests
- `docker-compose.yml` (worker and existing private web/AI auth wiring only),
  `infrastructure/compose/native-ollama.override.yml` (worker overlay only), `.env.example`
  (documented placeholders only), and `scripts/dev.ps1` (Mode B cleanup only)
- `reports/implementation/T-024.md`

No other paths. No dependencies, manifest/lockfile or Dockerfile edits, public contracts,
additional infrastructure, published ports, real credentials, or planning-document edits.

## Required implementation

1. **Authenticated boundary and contracts.** Reuse the existing signing, nonce, ownership,
   request-ID, and safe-error seams. Validate body size, shape, tool allowlist, idempotency key and
   IDs before writing. Add only the versioned internal job contracts explicitly authorized by D-046;
   reuse `JobCreated`, `JobStatus` and existing error schemas where sufficient and regenerate/check
   generated artifacts. Follow the verbs and paths in `ARCHITECTURE.md` §6. Do not add a web
   workspace dependency for the private transport. Bind every read/cancel/result/purge to the one-way
   session binding in the signed path or body; foreign and expired jobs receive the same safe not-found result. Address
   `RV42-SUG-001/002`: canonicalize or reject lowercase signer methods and protect both the exact
   internal root and its descendants, preserving the documented internal health check.
2. **Single admission transaction (D-046).** Stage the three existing T-010 daily quota rules at the
   web boundary, using a process-appropriate key and verified-ingress rules, without consuming the
   counters. Bind the opaque handle to the exact submission, session, and current window; keep the
   handle and bucket metadata as restricted as D-046 specifies. The Redis admission operation checks
   exact idempotent replay, handle validity, all daily rules, actual active jobs (default 2), and
   live queue capacity (configurable positive bounded cap, default 16), then charges and enqueues
   a new job once. Enforce same-key/different-input rejection; do not charge exact replays or any
   rejection. Simultaneous submit, cancel, purge, and ambiguous response loss must leave consistent
   job, counter, and queue state. Return `E_RATE_LIMITED`/429 and a safe integer `Retry-After`;
   fail closed on storage error. For `RV66-SUG-001`, derive the active/queue retry hint from the
   bounded lifecycle/lease rather than the daily quota reset. Do not mount any public `job.create`.
3. **Lifecycle and worker.** Use D-004's stream and consumer group with job IDs only, the existing
   job key builders/TTL helpers, and one worker by default. Persist only approved, ephemeral
   envelopes. Claim with a bounded lease, record coarse progress, and run a deterministic
   side-effect-free stub with a schema-valid result and no fabricated professional claims. Acknowledge
   only a committed terminal outcome, reclaim stale entries, cap delivery attempts per architecture,
   and prevent stale workers or duplicate deliveries from overwriting or recreating terminal jobs.
   Queued cancels finish immediately; running cancels complete at a safe boundary. Release capacity
   exactly once on terminal, expiry or purge. Bound worker waits, restarts, shutdown, and cleanup.
4. **Retention and deletion.** Reuse the verified purge, sweeper and TTL code. Delete raw input on
   all terminal paths; retain terminal metadata/results no longer than approved limits, and keep
   stream records payload-free and bounded. Mark purge incomplete if its bounded operation cannot
   confirm completeness. Prevent late writes after purge and invalidate outstanding admission
   handles. Wire the real signed web session-purge client: per `RV41-SUG-001`, a valid signed
   session cookie triggers purge even after its idle record expired. Preserve origin/cookie rules,
   storage-outage behavior and typed partial-deletion feedback.
5. **Observability.** Close `RV50-SUG-001–004`: one structured `http.request` event per request
   including errors, a bounded route classification without raw paths, the documented status/error
   mapping including 400/405/422, and actual web↔AI request-ID correlation using the web logger.
   Logs and metrics may contain bounded status/phase/count/timing data only; no job input, results,
   raw paths, credentials, raw IPs, forwarding chains, handles or bucket IDs. Assert with synthetic
   sentinels.
6. **Container wiring.** Keep AI, Redis and worker private; use existing HMAC settings with
   operator-supplied local values and no checked-in fallback. Defaults remain Mode A/mock; with
   no signing configuration protected calls fail closed. For `RV46-SUG-001` include the worker on
   the existing Mode B inference bridge and add an override-aware cleanup action to `scripts/dev.ps1`.
   Verify that cleanup in an isolated local Compose project so it cannot tear down the owner stack.
   Only topology validation and mock runtime are required here; no model pulls, duplicate Ollama,
   firewall changes or real provider requests.

## Acceptance and verification

- Deterministic component/contract tests cover legal and illegal transitions, normalized signer
  behavior, input limits, typed status/result/error, TTLs, and safe teardown.
- Internal workflow tests cover submit→queued→running→terminal→result→cleanup, exact replay,
  different-input key reuse, queue/session limits, concurrent admissions at the boundary, NAT and
  combined daily limits, storage failure, cancelled and crashed workers, and acknowledgement/reclaim.
  Use injected clocks and verified synthetic fixtures. Include a local private Redis integration of
  the actual admission and Streams operation with cached images; isolate test data and ports from
  the owner stack and give every artifact bounded lifetime. Deterministic CI must remain offline
  and need no live Redis; do not claim a fake proves script/Streams behavior.
- Security/privacy checks cover wrong or expired session, mismatched and expired handle, bounded
  internal payloads, concurrent purge versus enqueue/late worker, replay/capacity consistency,
  storage outage, partial purge, terminal cleanup, Redis persistence disabled, and sentinel absence
  across both runtime logs and responses. Existing tests must remain green.
- This task is deterministic runtime infrastructure. AI quality, AI E2E, model/architecture
  ablations and real-model runs are N/A. Stub budget: zero model calls and tokens; keep default
  worker concurrency 1 and approved job deadline; record observed queue wait/throughput, sample
  sizes and environment without inferring model performance or cloud cost.

Use PowerShell. Run the full mounted container Pytest suite (432 baseline), Ruff and mypy using the cached
`applysmart-ai:test` image (`prompts/task-018.md` command pattern), no host Python. Run contracts
build/typecheck/test and `scripts/generate-contracts.ps1 -Check`; web unit suite five consecutive
runs (234 baseline), web typecheck/lint/build, ten consecutive full Chromium runs (28 baseline,
separate `APPLYSMART_E2E_OUTPUT` directories outside the repo) and final web build. Run encryption
typecheck/test, structure, tracked and explicit changed/new-file secret scans, CI fixtures, and the
offline `structure,contracts,web,secrets,lockfile` subset as in `prompts/fix-T-010-01.md`. Keep CI
fixture and offline runs sequential. Report every exit code; do not retry a failing gate until green.

Validate Mode A and Mode B Compose config quietly. After green tests, use cached layers to deploy
changed Mode A services only. Verify affected service health, restart counts, web→AI connectivity,
Redis and mock worker lifecycle with synthetic data, and loopback-only host exposure. Leave the
healthy stack running. Provide numbered owner smoke instructions for `/intake` (local synthetic
PDF extract/reset) and a disposable `/vault` create/lock/unlock. Report that the internal job smoke
is automated and the public job UI and native inference are not part of this deployment.

## Report and stop

Write `reports/implementation/T-024.md` in the `AGENTS.md` format. Map acceptance and carried
findings to evidence; record scope, contract changes, reproducible commands, outputs, actual
performance, deployment, and limitations. Mark unavailable checks `NOT RUN`. Stop and escalate if
a contract beyond D-046, weakened privacy/atomicity, credentials, out-of-scope changes, external
downloads, or a missing mandatory check is needed. Do not implement T-025 or T-026, edit the task
board, or mark work `VERIFIED`. Independent review and the Manager gate follow.
