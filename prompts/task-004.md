# T-004 — Configuration, secrets, and environment contract

**Status:** `READY`
**Type:** Non-AI foundation
**Dependencies:** T-002 (`VERIFIED`), T-003 (`VERIFIED`)
**Decisions required:** None. D-006/D-012/D-017 inform the contract but do not need to be re-decided.
**Evaluation gate:** N/A — no AI behavior.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §5.1 (NFR-PRIV-*), §5.2 (NFR-SEC-*), §5.7 (NFR-DEV-*), §8 (open questions)
3. `ARCHITECTURE.md` §6.5 (error taxonomy), §12 (evaluation isolation), §16 (deployment), §17
   (configuration)
4. `PRIVACY.md` §6 (storage and retention) and §15 (open privacy decisions)
5. `THREAT_MODEL.md` §5.1, §5.2, §5.5
6. `DECISIONS.md` D-002, D-006, D-011, D-012, D-017, D-018
7. `NOTES.md` T-004
8. `REVIEW.md` §5
9. `reports/reviews/RV-004.md` and `reports/reviews/RV-007.md`

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Define one explicit environment contract for both services and implement it with typed validation:

- a single `.env.example` that documents every variable, its purpose, format, and whether it is
  required, optional, or required-in-production — with placeholder or empty values only;
- a server-only Zod configuration module for `apps/web`;
- an extended Pydantic-settings module for `services/ai`;
- fail-fast validation that names variables but never prints values;
- a redacted startup summary that never prints secret values;
- tests for valid, missing, invalid, and redaction cases in both services.

No real secrets, no `.env` file, no Compose, no secret manager, and no production deployment are part
of this task.

---

## 3. Hard constraints

1. Do **not** create, read, print, or modify `.env` or `.env.*` (other than creating `.env.example`).
2. Do **not** put a real or realistically usable credential in `.env.example`. Use empty values or
   obvious placeholders such as `<generate-with-openssl-rand-hex-32>`.
3. Do **not** add a dependency. Use `zod` (already present in the web app) and `pydantic` /
   `pydantic-settings` (already present in the AI service).
4. Do **not** add a secret manager, vault, cloud KMS, or external configuration service.
5. Do **not** modify planning documents, `prompts/`, contracts, or application behavior beyond the
   allowed paths.
6. Do **not** run Git write commands. Read-only commands only.
7. Do **not** log, echo, or return a secret value, a full environment dump, or a connection URL that
   contains a password.
8. Do **not** make `next build` require runtime secrets. The build must pass with no secret set.
9. Do **not** run Python tests with host Python. They run in the AI container.
10. Do **not** weaken an existing test or privacy control.

---

## 4. Allowed paths

```text
.env.example
apps/web/src/server/config/**
apps/web/src/instrumentation.ts
services/ai/src/config/**
services/ai/src/api/main.py
infrastructure/README.md
apps/web/**            (test files only)
services/ai/**         (test files only)
```

Nothing else. In particular, do not modify `apps/web/src/app/**` (except tests),
`apps/web/next.config.ts`, `apps/web/playwright.config.ts`, `services/ai/src/api/routes/**`,
`services/ai/src/api/errors.py`, `services/ai/src/api/middleware.py`, manifests, or lockfiles.

---

## 5. Environment contract

### 5.1 Naming

- Shared variables: `APPLYSMART_<NAME>` and the **exact same name** in both services.
- Web-only: `APPLYSMART_WEB_<NAME>`.
- AI-only: `APPLYSMART_AI_<NAME>` (the existing T-003 prefix).

### 5.2 Required variables

Define at least these, grouped in `.env.example`:

| Variable | Owner | Format | Required |
|---|---|---|---|
| `APPLYSMART_APP_ENV` | both | `development` \| `test` \| `production` | no (default `development`) |
| `APPLYSMART_LOG_LEVEL` | both | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR` | no (default `INFO`) |
| `APPLYSMART_PUBLIC_ORIGIN` | web | absolute URL | in production |
| `APPLYSMART_REDIS_URL` | both | `redis://[:password@]host:port/db` | in production |
| `APPLYSMART_SESSION_COOKIE_SECRET` | web | string, min 32 chars | in production |
| `APPLYSMART_INTERNAL_HMAC_SECRET` | both | string, min 32 chars | in production |
| `APPLYSMART_SESSION_IDLE_TTL` | web | duration (`90s`, `30m`, `12h`, `1d`) | no (default `12h`) |
| `APPLYSMART_SESSION_ABSOLUTE_TTL` | web | duration | no (default `24h`) |
| `APPLYSMART_RESULT_RETENTION` | both | duration | no (default `30m`) |
| `APPLYSMART_RATE_LIMIT_SESSION_DAILY` | web | positive int | no (default `20`) |
| `APPLYSMART_AI_INFERENCE_PROVIDER` | AI | `mock` \| `ollama` \| `vllm` | no (default `mock`) |
| `APPLYSMART_AI_INFERENCE_BASE_URL` | AI | absolute URL | no (required when provider is not `mock`) |
| `APPLYSMART_AI_INFERENCE_TIMEOUT` | AI | duration | no (default `90s`) |
| `APPLYSMART_AI_JOB_DEADLINE` | AI | duration | no (default `240s`) |

You may add a small number of clearly justified variables (for example `APPLYSMART_WEB_PORT`), but do
not invent a large surface. Every variable must be used or documented as reserved for a named task.

### 5.3 Rules

- Required-in-production means: when `APPLYSMART_APP_ENV=production`, a missing or empty value fails
  validation and names the variable. In `development`/`test`, a documented non-secret default is
  allowed, and the startup summary lists the missing production-required names (names only).
- Secrets are never given a real default. Placeholder/empty only.
- Shared variables must resolve to the same value in both services (same env var, same semantics).
- Unknown variables with a declared prefix are rejected (`extra="forbid"` on the AI side; strict
  object on the web side) or explicitly documented as ignored. Choose one behavior, test it, and
  document it.
- Durations accept `90s`, `30m`, `12h`, `1d`, or a plain integer number of seconds. Reject zero,
  negatives, non-numeric suffixes, and overflow. Both services implement the same semantics and share
  the same test vectors.
- Integers are positive and bounded (document the bound).

---

## 6. Required implementation

### 6.1 `.env.example`

- Every variable from §5, grouped by owner, with a comment stating:
  - purpose;
  - format/allowed values;
  - required / optional / required-in-production;
  - default behavior;
  - the owning task where it is consumed.
- Values are empty or `<placeholder>` strings. No real host names, tokens, passwords, or keys.
- A header states that this file contains no secrets and that a real `.env` must never be committed.

### 6.2 Web configuration

`apps/web/src/server/config/`:

- `env.ts` (or equivalent): a Zod schema, `getServerEnv()`, a test reset function, and a
  `toSafeSummary()` function.
- The module is server-only by location (`src/server`). No client component may import it.
- Errors: a `ConfigurationError` whose message contains variable names only. Never include
  `issue.received`, `issue.input`, or the raw environment.
- Bundle/import safety: `next build` must pass with no secrets set.

### 6.3 AI configuration

`services/ai/src/config/settings.py` (and small helpers if needed):

- Extend the T-003 `Settings` with the shared and AI variables from §5.
- Keep `ConfigurationError` value-free; extend the error mapper if aliases are used.
- Use `SecretStr` for secret fields and `Field(validation_alias=AliasChoices(...))` where a shared
  unprefixed name must be read.
- Add a `to_safe_dict()` (or equivalent) that returns only non-secret values and `[REDACTED]` for
  secrets.
- Update `_load_settings()`/`create_app()` in `src/api/main.py` to emit one redacted startup summary
  at `INFO` (names plus safe values only). Do not log the environment.

### 6.4 Startup summary

- One line or one structured record, for example:
  `config loaded app_env=development log_level=INFO secrets=[REDACTED] missing_production_required=[...]`.
- Never print secret values, connection URLs with credentials, or the full environment.
- Test with a sentinel secret value and assert it is absent from captured logs and error output.

---

## 7. Numbered steps

1. `git status --short` (read-only) and record it.
2. Inspect the existing AI settings and confirm the web app has no config module.
3. Write the contract table and `.env.example`.
4. Implement the duration/int parsing helpers and test vectors.
5. Implement the web Zod config, error mapping, redaction summary, and tests.
6. Implement the AI settings extension, alias handling, redaction summary, and tests.
7. Wire the AI startup summary in `main.py`; wire the web summary in `instrumentation.ts` in a way
   that cannot break `next build` without runtime secrets.
8. Document the variables and their purpose in `infrastructure/README.md`.
9. Run the web checks (§8).
10. Build and run the AI test image (§8).
11. Run the structure verifier.
12. Confirm `git status --short` shows only allowed paths.
13. Write `reports/implementation/T-004.md`.
14. Stop. Do not start T-005.

---

## 8. Tests and commands

### Web (host, pnpm)

```powershell
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build
```

Required cases:

- valid minimal environment parses; defaults applied;
- production without each required secret fails and names the variable;
- invalid URL, duration, and integer fail and name the variable;
- a sentinel secret value never appears in an error message or summary;
- `toSafeSummary()` returns `[REDACTED]` for secrets;
- unknown prefixed variable behavior matches the documented choice;
- `.env.example` contains every web variable (read the root file in the test);
- no `'use client'` module imports the server config;
- `next build` succeeds with no secrets set.

### AI (inside the container)

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
docker run --rm applysmart-ai:test
```

Required cases mirror the web cases, plus:

- shared names (`APPLYSMART_INTERNAL_HMAC_SECRET`, `APPLYSMART_REDIS_URL`,
  `APPLYSMART_RESULT_RETENTION`) are read through the same aliases documented in `.env.example`;
- `AliasChoices` precedence is tested;
- the startup summary contains `[REDACTED]` and never the sentinel;
- existing T-003 tests still pass.

### Structure

```powershell
pnpm run verify:structure
```

---

## 9. Acceptance criteria

1. `.env.example` lists every variable with purpose, format, requirement, and default; it contains no real credential.
2. Web config validates at runtime and rejects missing required-in-production or invalid values by naming variables only.
3. AI settings do the same, with aliases for shared variables.
4. Duration/integer parsing is identical in semantics across services and covered by the same vectors.
5. No secret value appears in errors, logs, summaries, or test output (sentinel test).
6. Startup summaries are redacted and list missing production-required variable names only.
7. `next build` passes with no secrets set.
8. All existing web and AI tests still pass; lint, typecheck, Ruff, and mypy pass.
9. No new dependency, `.env` file, or secret exists.
10. `pnpm run verify:structure` passes.
11. Only allowed paths changed; no Git write command ran.
12. `reports/implementation/T-004.md` is complete and honest.

---

## 10. Privacy and security requirements

- Secrets are `SecretStr`/redacted and never serialized to the client, logs, or errors.
- The web config is server-only; a boundary test enforces it.
- `.env.example` contains placeholders only; `.gitignore` already excludes `.env*` except
  `.env.example`.
- No environment dump, connection string with credentials, or full settings object is logged.
- Validation errors name fields, not values.
- No telemetry, external config service, or secret manager.
- Tests use monkeypatched env vars and synthetic sentinels only; never a `.env` file.

Threats touched: TM-009 (service secret handling), TM-013 (debug surface), TM-020/TM-034 (log
leakage), TM-033 (committed secrets). Requirements: NFR-SEC-014, NFR-PRIV-008, NFR-DEV-003.

---

## 11. Performance and evaluation requirements

- **Evaluation gate:** N/A. No AI behavior, model, prompt, or dataset. Do not create an evaluation
  result.
- **Performance:** configuration validation runs once at startup/first use. Do not claim a latency
  target; record if any measurement is trivial.

---

## 12. STOP conditions

Stop and report if:

- A new dependency, secret manager, or external service seems necessary.
- A real secret or `.env` file is encountered. Do not open it.
- `next build` would require runtime secrets to pass.
- Cross-service variable naming cannot be made consistent without a decision not covered here.
- A planning document or contract would need to change.
- An existing test would need to be weakened.
- Docker is unavailable for the AI tests (report them `NOT RUN` and set the status to `PARTIAL` or
  `BLOCKED`).
- The task cannot be completed honestly in one session.

Report the blocker, evidence, options, and the decision needed.

---

## 13. Report format

Write `reports/implementation/T-004.md`:

```markdown
# Implementation Report — T-004

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was defined and implemented, in 3-6 sentences.

## Environment contract
Table of variables: name, owner, format, required/default, purpose, consumed by.

## Files created or modified
- path - purpose

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Web Vitest - pass/fail, counts
- AI Pytest in container - pass/fail, counts
- Build without secrets - pass/fail
- Structure verifier - pass/fail

## Evaluation gate
N/A - non-AI task. No evaluation result is claimed.

## Privacy and security review
Secret handling, redaction evidence, boundary test, no .env, no values in logs.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
Known gaps and recommended next tasks.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-005 is a separate task and is not authorized by this prompt.
