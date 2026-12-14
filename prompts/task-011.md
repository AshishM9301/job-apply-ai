# T-011 — Ephemeral storage, TTL, and cleanup primitives

**Status:** `READY`
**Type:** Non-AI foundation (privacy-critical)
**Dependencies:** T-008 (`VERIFIED`), T-009 (`VERIFIED`)
**Decisions:** D-004 (Redis Streams + single worker), D-011 (no persistent career data), D-017 (retention
defaults), D-018 (no telemetry)
**Evaluation gate:** N/A — no AI behavior, model, prompt, dataset, or quality claim.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md` §2, §3.1, §3.2, §3.3, §3.8, §4, §6, §7.
2. `SPEC.md` FR-JOB-007, NFR-PRIV-004–008, NFR-SEC-007, and §8.
3. `ARCHITECTURE.md` §7.2–§7.3 (queue, state machine, cleanup), §15.1 (Redis keys), §15.3 (no server
   database), §16 (private, non-persistent Redis), §17 (configuration).
4. `PRIVACY.md` §6.1 (principles), §6.2 (retention schedule), §6.3 (cleanup triggers), §6.4 (logs).
5. `THREAT_MODEL.md` §5.2 (TM-008–TM-011, TM-023) and the cleanup/deletion rows.
6. `DECISIONS.md` D-004, D-011, D-017, D-018.
7. `NOTES.md` T-011, T-024, T-027, T-047.
8. `REVIEW.md` §5, §8.5, §8.6.
9. `services/ai/src/api/main.py`, `services/ai/src/config/settings.py`,
   `services/ai/src/security/nonce.py` (store-interface pattern), `services/ai/tests/**`.
10. `apps/web/src/server/session/service.ts` and `purge.ts` (how the binding is produced and how the
    purge seam is invoked).
11. `.env.example`, `infrastructure/README.md`, `docker-compose.yml` (Redis auth, no persistence).

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Define the ephemeral-storage contract that every later job feature uses, before any job exists:

- namespaced Redis key builders that reject malformed IDs and bindings (key-injection safe);
- TTL constants with documented defaults and hard caps from `PRIVACY.md` §6.2;
- a cleanup contract for terminal transitions and for session purge;
- an idempotent, bounded orphan sweeper;
- no-op metrics/observability hooks (T-012 owns real metrics);
- deterministic tests with an injectable clock and an in-memory store.

No job records, no queue, no worker, no HTTP routes, and no AI workflow are part of this task.

---

## 3. Requirements

| Requirement | What it demands |
|---|---|
| FR-JOB-007 | Raw input is deleted at terminal state; results expire no later than 30 minutes after terminal by default. |
| NFR-PRIV-004 | Temporary retrieval indexes/embeddings are job-scoped and destroyed at job cleanup. |
| NFR-PRIV-005 | Defaults: input deleted at terminal; results ≤30 min after terminal; session 12h idle / 24h absolute; operator-configurable. |
| NFR-PRIV-006 | Cleanup runs for succeeded, failed, cancelled, and expired jobs, including queued/interrupted work. |
| NFR-PRIV-007 | Deletion accounts for queue entries, checkpoints, temporary files, logs, failed jobs, and derived indexes. |
| NFR-SEC-007 | Redis requires auth, has no persistence, has limits, and stores only TTL-bound ephemeral data. |

Threats: TM-008 (Redis exposure), TM-010/TM-011 (queue/payload tampering), TM-023 (cross-job leakage).

---

## 4. Dependencies and constraints

- No new dependency. Use the `redis` client already present in `services/ai` (`redis==6.4.0`).
- Do **not** change `.env.example`, `services/ai/src/config/**`, `docker-compose.yml`, or the Redis
  command line. Use `Settings.result_retention` where it already exists; define other TTLs as module
  constants with documented defaults and hard caps.
- Do **not** implement the nonce store again; `security/nonce.py` already owns `nonce:{nonce}`.
- Do **not** add HTTP routes, job schemas, or worker code. T-024 consumes these primitives.
- Python runs only in the AI container; rebuild `applysmart-ai:test` only if a Dockerfile/pyproject
  change is required (it is not expected).

---

## 5. Scope

### 5.1 Key namespace

Implement builders that produce exactly the documented keys and reject anything else:

| Builder | Key | TTL |
|---|---|---|
| job | `job:{jobId}` | terminalAt + result retention |
| job input | `job:input:{jobId}` | deleted at terminal; hard max 30 min from creation |
| job result | `job:result:{jobId}` | terminalAt + result retention (≤30 min default) |
| session jobs | `session_jobs:{binding}` | session lifetime |
| idempotency | `idem:{binding}:{hash}` | 10 min |
| dead stream | `stream:jobs:dead` | 24 h |

Rules:

- `jobId` must match a documented opaque format (for example `job_[A-Za-z0-9_-]{16,54}`); reject
  anything with `:`, whitespace, newline, or out-of-range length before building a key.
- `binding` must be exactly 64 lowercase hex characters (HMAC-SHA256 hex); reject otherwise.
- `hash` must be 64 lowercase hex characters; reject otherwise.
- Builders must be pure and total on valid input; invalid input raises a typed error whose message
  contains no value. Never interpolate an unvalidated string into a key.
- Do not use `KEYS`. Any enumeration uses `SCAN` with `MATCH` and a bounded iteration budget.

### 5.2 TTL policy

- One module owns the defaults and the hard caps from `PRIVACY.md` §6.2; document each in a docstring or
  table in the module.
- Result TTL is `min(configured result_retention, 1800s)`; input hard maximum is 1800 s from creation;
  idempotency is 600 s; dead-stream entries 24 h.
- Every write API must require an explicit TTL or apply a documented default; there must be no code path
  that writes a key without a TTL.
- A TTL of zero or a negative value is rejected.

### 5.3 Store interface

- Define a small async store interface (set with TTL, get, delete, exists, ttl, sadd/smembers/srem,
  scan) with:
  - a Redis implementation using `redis.asyncio` and the existing `APPLYSMART_REDIS_URL`;
  - an in-memory implementation with an injectable clock for deterministic tests.
- The Redis client is created lazily (never at import or during `next build`; the AI service has no
  build-time Redis anyway, but keep import safety).
- Store failures raise a typed `StorageUnavailableError`; no driver text, URL, or key value escapes.

### 5.4 Terminal cleanup contract

Implement `cleanupTerminalJob(store, jobId, terminalAt)`:

1. delete `job:input:{jobId}` first (raw input is the most sensitive);
2. set/extend `job:{jobId}` and `job:result:{jobId}` TTL to `terminalAt + result_retention`;
3. remove the job ID from `session_jobs:{binding}` when the binding is supplied;
4. be idempotent: a second call succeeds and changes nothing observable;
5. never touch another job's keys;
6. return a small result describing what was deleted/updated (key names and booleans only).

Also implement `cleanupExpiredOrphan(store, jobId)` for jobs that never reached a terminal state
(queued/interrupted): delete input, mark/allow metadata expiry, and never leave an input key behind.

### 5.5 Session purge contract

Implement `purgeSessionBinding(store, binding)`:

- delete every `job:*`, `job:input:*`, and `job:result:*` key for the job IDs listed in
  `session_jobs:{binding}`;
- delete `idem:{binding}:*` using a bounded `SCAN MATCH`;
- delete `session_jobs:{binding}` itself;
- return `{deleted: n, complete: boolean}` and be idempotent;
- if the iteration budget is exceeded, return `complete: false` and rely on TTL as the backstop (never
  silently claim completion);
- never accept a raw session ID; only the 64-hex binding.

Do **not** wire this into the web `session.delete` seam; T-024 owns the authenticated internal endpoint
and the `RV41-SUG-001` behavior (purge even when the session record is absent).

### 5.6 Orphan sweeper skeleton

- `sweep(store, now, budget)` scans the job namespace with `SCAN`, bounded by a documented maximum
  number of keys and iterations per run;
- for each job id, delete `job:input:*` when the job has no terminal metadata or is past its expiry;
- delete expired empty `session_jobs` sets;
- never delete a key outside the job/session-job namespaces it owns;
- idempotent and safe to run concurrently (no destructive assumption about other workers);
- no scheduling/daemon in this task (T-027 owns lifecycle integration).

### 5.7 Hooks

- Define a minimal `CleanupMetrics` protocol with no-op methods (for example `cleanupRun(durationMs,
  keysDeleted)`, `cleanupFailure(reasonCode)`).
- Do not implement counters, exporters, or logging of payloads. T-012 wires real observability.
- Do not log key values beyond the job ID or binding-free identifiers; prefer counts.

---

## 6. Allowed paths

```text
services/ai/src/storage/**
services/ai/src/security/**            (only if a shared typed error belongs there; prefer storage/)
services/ai/tests/**
apps/web/src/server/session/**         (only if a shared constant is strictly required; prefer none)
apps/web/** (test files only)
reports/implementation/T-011.md
```

Nothing else. Do not modify `services/ai/src/api/**`, `services/ai/src/config/**`,
`services/ai/src/security/nonce.py`, `services/ai/pyproject.toml`, `services/ai/uv.lock`,
`docker-compose.yml`, `apps/web/src/server/trpc/**`, contracts, planning documents, or other prompts.

---

## 7. Numbered steps

1. Run `git status --short` and record it (the tree is clean at HEAD `889e7b7`).
2. Create `services/ai/src/storage/` with the key builders and typed errors.
3. Implement the TTL policy module with defaults and hard caps.
4. Implement the store interface, the in-memory store with injectable clock, and the lazy Redis store.
5. Implement terminal cleanup, expired/orphan cleanup, session purge, and the bounded sweeper.
6. Add the no-op cleanup metrics protocol.
7. Write the required tests (§8).
8. Run every check in §8 and capture exact output.
9. Confirm `git status --short` shows only allowed paths.
10. Write `reports/implementation/T-011.md` using §10.
11. Stop. Do not start T-010, T-012, T-024, or T-027.

---

## 8. Required tests and commands

All tests deterministic and offline. Use the in-memory store and an injectable clock. Do not weaken
existing tests.

### 8.1 Key builders

- Valid inputs produce exactly the documented key strings.
- `jobId` containing `:`, `..`, whitespace, a newline, or an out-of-range length is rejected with a
  typed error; the error message contains no input value.
- Non-hex or wrong-length bindings and hashes are rejected.
- No builder accepts an empty string.

### 8.2 TTL policy

- Every write helper applies a TTL; a zero/negative TTL is rejected.
- Result TTL is clamped to the 30-minute hard cap even if a larger value is configured.
- Idempotency TTL is 600 s; dead-stream TTL is 24 h; input hard cap is 1800 s.

### 8.3 Terminal cleanup

- Deletes the input key first and sets result/metadata TTLs relative to `terminalAt`.
- Removes the job from `session_jobs:{binding}` when supplied.
- Idempotent: a second call succeeds and yields no deletion.
- Never touches another job's keys (two-job test).
- Works for succeeded, failed, cancelled, and expired terminal states (parameterized).

### 8.4 Orphan cleanup

- A queued job with input but no terminal metadata has its input deleted.
- A job already past expiry is cleaned.
- A second run is a no-op.

### 8.5 Session purge

- Removes all job/input/result keys for the binding's job list, the `idem:{binding}:*` keys within the
  budget, and the session-jobs set.
- Idempotent; returns `complete: false` when the scan budget is exhausted and leaves TTL as backstop.
- Does not delete another binding's keys (two-binding test).
- Rejects a non-64-hex binding.

### 8.6 Sweeper

- Deletes only orphaned inputs and empty session-job sets inside its namespaces.
- Respects the key/iteration budget (assert the number of `SCAN` calls is bounded).
- Two consecutive runs are idempotent.
- A store failure surfaces as `StorageUnavailableError` with no driver text.

### 8.7 Sanitization

- Sentinel payload, secret, Redis URL, and session binding never appear in logs, exception messages, or
  returned values (results carry counts/booleans and job IDs only).

### 8.8 Regression and gates

```powershell
docker run --rm applysmart-ai:test
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src applysmart-ai:test sh -c "/app/.venv/bin/ruff check --no-cache src tests; /app/.venv/bin/mypy --cache-dir=/tmp/mypy-cache src"
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src applysmart-ai:test /app/.venv/bin/pytest -q -p no:cacheprovider
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build
pnpm run verify:structure
```

- AI suite must report the previous 232 passed + 1 skipped plus the new tests.
- Do not rebuild the image unless a dependency changed; if it did, rebuild and say so.
- Web suite should remain 97 passed; report any change.
- `next build` with no `APPLYSMART*` variables must pass.

---

## 9. Acceptance criteria

1. Key builders emit exactly the documented keys and reject malformed job IDs, bindings, and hashes.
2. Every write path applies a documented TTL; the result TTL is clamped to ≤30 minutes.
3. Terminal cleanup deletes raw input first, applies result/metadata TTLs, and removes the job from the
   session index; it is idempotent and job-scoped.
4. Queued/interrupted (never-terminal) jobs lose their input.
5. Session purge deletes job, input, result, idempotency, and index keys for one binding only; it is
   idempotent and reports `complete: false` instead of over-claiming.
6. The sweeper is bounded, idempotent, and confined to its namespaces.
7. Store failures are typed and sanitized; no driver text, URL, key, or payload leaks.
8. No new dependency, config, Compose, or route change.
9. Existing AI and web suites, Ruff/mypy, build, and `pnpm run verify:structure` pass.
10. Only allowed paths changed; no Git write command ran.
11. `reports/implementation/T-011.md` is complete and honest, including any `NOT RUN` check.

---

## 10. Report format

Write `reports/implementation/T-011.md`:

```markdown
# Implementation Report — T-011

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was implemented and why, in 3–6 sentences.

## Storage contract
Key builders and validation, TTL table with defaults and hard caps, store interface, cleanup order,
purge semantics, sweeper bounds, hooks.

## Files created or modified
- path — purpose

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Tests
- Key builder tests — pass/fail, cases
- TTL tests — pass/fail
- Terminal/orphan cleanup — pass/fail
- Session purge — pass/fail
- Sweeper — pass/fail
- Sanitization — pass/fail
- AI suite + Ruff/mypy — pass/fail, counts
- Web regression + build — pass/fail
- Structure verifier — pass/fail
- Not run — exact reason

## Evaluation gate
N/A — no AI behavior. No accuracy or quality claim.

## Privacy and security review
What is stored, for how long, deletion order, what the sweeper can and cannot see, residual risks.

## Deviations from the task
None, or exact description and justification.

## Limitations, risks, and follow-ups
Wiring into T-024 (purging when the session record is absent), T-027 lifecycle, T-012 metrics,
T-047 audit, PS7/Node22 debt.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-010, T-012, T-024, and T-027 are separate tasks and are not authorized by this prompt.
