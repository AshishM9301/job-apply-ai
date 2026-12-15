# T-012 — Observability, redaction, and request IDs

**Status:** `READY`
**Type:** Non-AI foundation (privacy-critical)
**Dependencies:** T-009 (`VERIFIED`), T-011 (`VERIFIED`)
**Decisions:** D-017 (retention defaults), D-018 (no telemetry), D-012 (request context)
**Evaluation gate:** Component + workflow (deterministic). No model, no accuracy claim.

---

## 1. Read before editing

1. `AGENTS.md` §3.1, §3.2, §3.3, §3.8, §6, §7.
2. `SPEC.md` NFR-OBS-001–004, NFR-PRIV-008, NFR-SEC-015.
3. `ARCHITECTURE.md` §18 (observability), §17 (configuration), §6.5 (error taxonomy).
4. `PRIVACY.md` §6.4 (allowed/forbidden log fields), §6.5.
5. `THREAT_MODEL.md` TM-013, TM-014, TM-020, TM-034.
6. `DECISIONS.md` D-012, D-017, D-018.
7. `NOTES.md` T-012, T-011, T-024.
8. `apps/web/src/server/config/env.ts`, `apps/web/src/instrumentation.ts`,
   `apps/web/src/server/trpc/init.ts`, `apps/web/src/app/health/route.ts`.
9. `services/ai/src/api/main.py`, `middleware.py`, `errors.py`, `readiness.py`,
   `services/ai/src/config/settings.py`, `services/ai/src/storage/metrics.py`,
   `services/ai/tests/**`.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Introduce one structured, allowlisted logging and metrics contract for both services, and prove that
payloads, secrets, and identifiers cannot reach logs, metrics, or client errors:

- JSON log events with a fixed key allowlist and value shapes;
- request-scoped context (`requestId`, later `jobId`/`tool`/`phase`) propagated web → AI;
- an in-process metrics registry with fixed names and label enums, no exporter;
- sanitized error serialization (code + request ID only);
- sentinel tests that fail if any forbidden value appears.

No dashboards, alerting, external APM, trace exporters, or log shipping.

---

## 3. Logging contract

### 3.1 Event shape

One JSON object per line, exactly these keys (absent keys are omitted):

```text
ts (ISO-8601 UTC), level (DEBUG|INFO|WARNING|ERROR), service (web|ai),
event (dotted enum-like name), requestId (optional, ^[A-Za-z0-9_-]{8,64}$),
jobId (optional, ^job_[A-Za-z0-9_-]{16,54}$), tool (optional, lowercase snake),
phase (optional, lowercase snake), durationMs (optional, non-negative number),
status (optional, enum), errorCode (optional, ^E_[A-Z_]+$),
counts (optional, flat map of string→non-negative integer, key enum-limited)
```

Rules:

- Unknown keys are **dropped before serialization** and counted in
  `log_dropped_fields_total` (a metric). They must never appear in output, even at DEBUG.
- Values that do not match the pattern/enum are replaced with `"invalid"` (never echoed) and counted.
- No free-form message, exception text, stack, URL, header, or body field exists in the schema.
- Never log: resume/JD text, prompts, model messages, evidence text, answers, names, emails, phones,
  cookies, session IDs, session bindings, tokens, passphrases, vault data, raw IPs, user agents, full
  URLs with query strings.
- `LOG_LEVEL` filters events; it must not widen the allowlist.

### 3.2 Web module

`apps/web/src/server/observability/`:

- `logger.ts` — `logEvent(level, event, fields)`; server-only; writes one JSON line via `console`.
- `context.ts` — request-scoped context helper (request ID resolution; optional job/tool/phase).
- `redact.ts` — URL userinfo/query stripping and value-shape validation helpers.
- `metrics.ts` — see §4.
- `errors.ts` — `toSafeErrorPayload(errorCode, requestId)` used by the tRPC formatter and routes.

Wire it in:

- `instrumentation.ts` — replace the free-form startup line with one `config.loaded` event carrying only
  the existing safe summary counts/booleans (no secret values, no URLs with userinfo).
- `server/trpc/init.ts` — error formatter returns code + request ID only; log one `trpc.error` event
  with `errorCode` and `requestId` (no message text).
- Existing `system.health` and `session.*` behaviour must not change.

### 3.3 AI module

`services/ai/src/observability/`:

- `logger.py` — same schema and allowlist; uses the standard `logging` module with a JSON formatter and
  a field allowlist filter (do not add a dependency).
- `context.py` — read `request.state.request_id` (set by T-009's middleware) and expose it to handlers.
- `redact.py` — URL/value sanitizers mirroring the web rules.
- `metrics.py` — see §4.

Wire it in `services/ai/src/api/middleware.py` and `services/ai/src/api/main.py`:

- one `http.request` event per request with `requestId`, `status`, `durationMs`, `errorCode` (when
  available); no path, query, body, or header values;
- the existing startup configuration summary keeps its current information but is emitted through the
  new logger as a `config.loaded` event with the same redaction guarantees;
- T-009 auth rejection logging keeps a stable reason code and request ID only.

Do not log inside provider adapters, prompt assembly, or storage primitives in this task.

---

## 4. Metrics contract

In-process registry, no exporter, no HTTP endpoint, no background flusher.

Fixed names and label enums:

| Metric | Type | Labels |
|---|---|---|
| `http_requests_total` | counter | `service` (web/ai), `route` (fixed enum), `status` (2xx/3xx/4xx/5xx) |
| `http_request_duration_ms` | histogram | `service`, `route` |
| `ai_calls_total` | counter | `provider` (mock/ollama), `outcome` (ok/timeout/unavailable/response_error) |
| `ai_retries_total` | counter | `provider` |
| `schema_failures_total` | counter | `stage` (parse/validate/repair) |
| `cleanup_keys_deleted_total` | counter | `kind` (job/input/result/idem/session_index) |
| `cleanup_lag_ms` | gauge | — |
| `queue_depth` | gauge | — |
| `log_dropped_fields_total` | counter | `service` |

Rules:

- Unknown metric name or label key raises a typed error in tests and is ignored at runtime (counted,
  not serialized with the bad label).
- No label may contain an ID, input, output, prompt, URL, cookie, token, or IP.
- Values are numeric only; no string labels beyond the enums above.
- The registry exposes a snapshot for tests; nothing is exported off-host.

---

## 5. Request-ID correlation

- Web resolves or generates the ID (existing T-009 signer sends `X-Request-ID`).
- AI resolves the inbound ID or generates one (existing middleware) and every log/metric context uses
  that value.
- A test proves one end-to-end ID appears in both the web event and the AI event for the same logical
  request (simulated in-process; no network).
- Malformed inbound IDs are replaced, never echoed.

---

## 6. Allowed files

```text
apps/web/src/server/observability/**
apps/web/src/instrumentation.ts
apps/web/src/server/trpc/init.ts
apps/web/** (test files only)
services/ai/src/observability/**
services/ai/src/api/middleware.py
services/ai/src/api/main.py
services/ai/tests/**
reports/implementation/T-012.md
```

Nothing else. Do not add a dependency, change `.env.example`, config schemas, Compose, routes,
contracts, datasets, planning documents, or other prompts.

---

## 7. Numbered steps

1. `git status --short` (tree is clean at HEAD `00fb8ed`).
2. Implement the web logger, context, redaction, metrics, and error payload modules.
3. Implement the AI logger/filter, context, redaction, and metrics modules.
4. Wire instrumentation, the tRPC error formatter, and the AI request middleware.
5. Write the required tests (§8).
6. Run every command in §8 and capture exact output.
7. Deploy locally in Mode A and verify runtime logs and health (§9).
8. Confirm only allowed files changed.
9. Write `reports/implementation/T-012.md`.
10. Stop.

---

## 8. Required tests and commands

Deterministic and offline.

### 8.1 Logging

- One JSON line per event with exactly the allowed keys; unknown keys dropped and counted.
- Pattern/enum violations replaced with `"invalid"`, never echoed.
- `LOG_LEVEL=DEBUG` does not enable payload fields.
- Sentinel test: a synthetic resume/JD/prompt/output/cookie/session/binding/token/URL-with-query string
  never appears in captured logs, metrics labels, or error responses.
- Startup `config.loaded` event contains no secret values or credentialed URLs (reuse the T-004
  sentinel).

### 8.2 Metrics

- Counters/histograms increment with fixed labels; snapshots are numeric.
- Unknown name/label is rejected (test) and ignored (runtime) without serializing the bad label.
- No metric label contains an ID or payload sentinel.

### 8.3 Errors and correlation

- Error payloads contain only `code` and `requestId`; no stack, message, hostname, or key.
- One logical request yields the same request ID in web and AI events.
- Malformed inbound request IDs are replaced.

### 8.4 Commands

```powershell
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src applysmart-ai:test /app/.venv/bin/pytest -q -p no:cacheprovider
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src applysmart-ai:test sh -c "/app/.venv/bin/ruff check --no-cache src tests; /app/.venv/bin/mypy --cache-dir=/tmp/mypy-cache src"
pnpm run verify:structure
```

Baselines: web 97 tests; AI 344 passed + 1 skipped. Both must grow by the new tests and stay green.

---

## 9. Local deployment verification

After the suites pass, rebuild and start Mode A, then verify:

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --no-color --tail 100
```

- All three services healthy; web `/health` 200.
- Container logs are JSON lines with allowed keys only; no sentinel, secret, URL with credentials, or
  request body appears.
- No restart loops.

Leave the stack running for owner testing and record the result. If deployment fails, report it and
stop — do not patch around it.

---

## 10. Acceptance criteria

1. Both services emit one structured JSON event per log call with the fixed allowlist.
2. Unknown fields are dropped and counted; invalid values become `"invalid"`.
3. `LOG_LEVEL=DEBUG` cannot enable payload logging.
4. No sentinel input, output, prompt, cookie, session ID/binding, token, or credentialed URL appears in
   logs, metrics, or error payloads.
5. Metrics registry uses fixed names/label enums with numeric values and no exporter.
6. Error payloads carry only a code and request ID.
7. Request IDs correlate web and AI events; malformed IDs are replaced.
8. Existing behaviour and tests are unchanged (health, session, config summary information).
9. Web and AI suites, lint/typecheck/build, Ruff/mypy, and `pnpm run verify:structure` pass.
10. Local Mode A deployment is healthy with clean JSON logs.
11. No dependency, config schema, Compose, route, or contract change.
12. Only allowed files changed; no Git write.
13. `reports/implementation/T-012.md` is complete and honest.

---

## 11. Privacy and security requirements

- The allowlist is the control: a field not on it cannot be logged, whatever the caller passes.
- No request/response bodies, headers, cookies, or exception text are logged, including on errors.
- No external telemetry, APM, tracing, analytics, or crash reporting; no network calls.
- Metrics stay in-process and contain no user data.
- Tests use synthetic sentinels only; never a `.env` or real credentials.
- Threat mapping: TM-013, TM-014, TM-020, TM-034; NFR-OBS-001–004, NFR-PRIV-008, NFR-SEC-015.

---

## 12. Performance

Measure logger overhead per event (for example 10,000 events, report microseconds/event) and record it
as an observation, not a target. Do not claim production throughput.

---

## 13. Environment constraints

- Windows host; PowerShell 5.1 compatible commands.
- Python only in the AI container.
- No dependency installs, image pulls, or model downloads.
- PowerShell 7 and pinned Node 22 remain unverified environment debt.

---

## 14. STOP conditions

Stop and report if: a dependency is needed; a payload field seems necessary in logs; the allowlist
cannot express a required operational signal without user data; a config/contract change is required; a
change outside the allowed paths seems necessary; an existing test or privacy control would need
weakening; or the task cannot be completed honestly in one session.

---

## 15. Report format

```markdown
# Implementation Report — T-012

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## Logging and metrics contract
Event schema, allowlist enforcement, value validation, metric names/labels, drop counting.

## Correlation
How the request ID flows web → AI and is proven.

## Files created or modified

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Evaluation gate
- Component: logging/metrics/redaction test counts
- Workflow: request correlation, startup event, error payload
- AI end-to-end: N/A (no model)
- Performance: logger overhead observation

## Privacy and security review
What is logged, what is structurally impossible to log, sentinel evidence, residual risk.

## Deployment verification
Mode A status, health, log sample (redacted), restart check.

## Deviations

## Limitations, risks, and follow-ups

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-024 and all other tasks are not authorized by this prompt.
