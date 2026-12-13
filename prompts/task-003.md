# T-003 — AI service bootstrap (FastAPI)

**Status:** `READY`
**Type:** Non-AI (service foundation; no model or AI behavior)
**Dependencies:** T-001 (`VERIFIED`)
**Decisions required:** None. No Proposed decision is needed for this task.
**Evaluation gate:** N/A — no AI behavior, model, prompt, or dataset is involved.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §5.2 (NFR-SEC-*), §5.4 (NFR-REL-*), §5.5 (NFR-OBS-*), §5.7 (NFR-DEV-*), §6
3. `ARCHITECTURE.md` §4 (boundaries), §6.3 (internal FastAPI surface), §6.5 (error taxonomy), §12
   (evaluation isolation), §16 (deployment), §17 (configuration), §18 (observability)
4. `PRIVACY.md` §2, §6.4
5. `THREAT_MODEL.md` §4, §5.2, §5.5
6. `DECISIONS.md` D-006, D-011, D-012, D-016, D-018
7. `NOTES.md` T-003
8. `REVIEW.md` §5
9. `reports/reviews/RV-001.md` (T-001 review) and `reports/reviews/RV-003.md` (verifier revision)

If any document contradicts this prompt, stop and report the conflict. Do not improvise.

---

## 2. Objective

Bootstrap `services/ai` as a minimal, typed, testable FastAPI service: an app factory, a health route,
a readiness route backed by an extensible check registry, a sanitized error shape, a request-ID
middleware, a Pydantic settings skeleton, Ruff and type-check configuration, Pytest tests, and a
multi-stage non-root Dockerfile whose tests run **inside the container**.

This task establishes the AI service's container and test pipeline. It does **not** add jobs, a
queue, Redis, a worker, inference, LangGraph, prompts, contracts, or any AI behavior.

---

## 3. Hard constraints

1. Do **not** add Redis, a queue, a worker, a model client, LangGraph, LangChain, prompts, job
   endpoints, or contracts. Those belong to later tasks.
2. Do **not** add a database, ORM, auth provider, or external service.
3. Do **not** add analytics, telemetry, APM, tracing, or crash reporting.
4. Do **not** create or modify `.env`, `.env.*`, credentials, keys, or certificates. Tests must use
   monkeypatched environment variables, never a `.env` file.
5. Do **not** edit planning documents or `prompts/`.
6. Do **not** run `git init`, `git add`, `git commit`, `git push`, `git reset`, `git clean`, or any
   destructive Git command. Read-only Git commands are allowed.
7. Do **not** run Python, Pytest, Ruff, or mypy with host Python. All Python commands run inside the
   AI container once the image exists.
8. Do **not** expose a host port on `0.0.0.0`. Local container runs publish on `127.0.0.1` only.
9. Do **not** use floating versions or `latest` tags. Pin Python dependencies and the base image
   digest; commit a lockfile.
10. Do **not** weaken or skip a test to get a green run. A check that cannot run is reported
    `NOT RUN`.

---

## 4. Allowed paths

```text
services/ai/**
```

Nothing else. Do not modify root files, `apps/web/**`, `packages/**`, `scripts/verify-structure.ps1`,
`scripts/test-verify-structure.ps1`, or any planning document.

---

## 5. Authorized network access

Only during the container build:

| Destination | Purpose |
|---|---|
| Docker Hub / container registry | Pull the pinned Python base image and any build-stage image |
| PyPI (`pypi.org`, `files.pythonhosted.org`) | Install pinned Python dependencies inside the image |

No other network access. Do not fetch model weights, external repositories, or source code.

---

## 6. Required implementation

### 6.1 Layout

```text
services/ai/
  pyproject.toml
  <lockfile>                     uv.lock or requirements.lock (choose one, document it)
  Dockerfile
  .dockerignore
  README.md                      update the placeholder to describe the service
  src/
    api/
      __init__.py
      main.py                    app factory + uvicorn entry
      middleware.py              request ID
      errors.py                  error shape + handlers
      routes/
        __init__.py
        health.py                /internal/v1/health and /ready
      readiness.py               check registry
    config/
      __init__.py
      settings.py                Pydantic settings skeleton
    schemas/
      __init__.py
      errors.py                  ErrorBody / ErrorResponse models
  tests/
    conftest.py
    test_health.py
    test_readiness.py
    test_errors.py
    test_settings.py
    test_routes.py
```

Keep the existing scaffold directories. Add `__init__.py` only where needed.

### 6.2 Python and dependencies

- Use the current stable CPython supported by FastAPI/Pydantic; minimum 3.12. Pin the exact minor
  version in the Dockerfile and `pyproject.toml` (`requires-python`).
- Choose one reproducible dependency workflow (`uv` with `uv.lock`, or pip with a fully pinned
  `requirements.lock`). Document the choice in the report. The lockfile must pin every transitive
  dependency exactly; direct dependencies are also exact in `pyproject.toml`.
- Direct runtime dependencies: `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`.
- Dev dependencies: `pytest`, `httpx`, `ruff`, `mypy` (or an equivalent Python-based type checker).
- No `requirements.txt` with floating ranges. No `pip install <pkg>` without a pin.

### 6.3 Configuration skeleton

`src/config/settings.py`:

- `Settings(BaseSettings)` with `env_prefix="APPLYSMART_AI_"` and `extra="forbid"`.
- Minimal fields needed now, for example:
  - `app_env`: `Literal["development", "test", "production"]` (default `development`)
  - `service_name`: `str = "ai"`
  - `service_version`: `str = "0.1.0"`
  - `log_level`: `Literal["DEBUG", "INFO", "WARNING", "ERROR"]` (default `INFO`)
  - `inference_provider`: `Literal["mock", "ollama", "vllm"]` (default `mock`)
  - `inference_base_url`: optional URL, default `None`
  - `inference_timeout_seconds`: positive int, default `90`
  - `job_deadline_seconds`: positive int, default `240`
- Use `field_validator`/`Field` constraints for positivity and URL validation.
- Provide a cached `get_settings()` for dependency injection and a test override.
- On invalid configuration, startup fails with a message naming the **field** only. Never print the
  supplied value, environment dump, or secret.
- No secrets are introduced in this task. T-004 owns the full environment contract.

### 6.4 FastAPI application

`src/api/main.py`:

- `create_app(settings: Settings | None = None) -> FastAPI` factory; module-level `app` for uvicorn.
- Disable interactive docs by default (`docs_url=None`, `redoc_url=None`, `openapi_url=None`) or
  enable them only when `app_env == "development"`. Record the choice. No debug routes.
- `title="ApplySmart AI"`, `version` from settings, `debug=False`.
- Register the request-ID middleware and the exception handlers.
- Mount only the health router. There must be no job, inference, admin, or debug route.

### 6.5 Health and readiness

`/internal/v1/health` (GET):

```json
{ "status": "ok", "service": "ai", "version": "0.1.0" }
```

- HTTP 200, `Cache-Control: no-store`.
- No environment, dependency versions, hostname, uptime, memory, Git SHA, or stack.

`/ready` (GET):

- Runs a readiness registry of named checks. Default registry is empty in T-003 because no
  dependency exists yet.
- All checks pass → 200 `{ "status": "ready" }`.
- Any check fails → 503 `{ "status": "not_ready" }` with no exception text, hostnames, or stack.
- A check is an injected callable/interface so tests can register a failing check without Redis.
- Readiness must not expose which secret or config value is missing.

### 6.6 Request ID and error shape

- Middleware generates a cryptographically random opaque request ID (for example `req_<hex>`), or
  accepts a client `X-Request-ID` only if it matches `^[A-Za-z0-9_-]{8,64}$`; otherwise it generates
  one. Return it in `X-Request-ID`.
- Never log request bodies, headers, cookies, or query values.
- Error body:

```json
{ "error": { "code": "E_INTERNAL", "message": "An internal error occurred.", "requestId": "req_..." } }
```

- Known handlers:
  - unhandled exception → 500 `E_INTERNAL`, generic message, no stack or exception text;
  - `HTTPException` → its status with a safe mapped code/message;
  - `RequestValidationError` → 422 `E_VALIDATION` with field paths only (no echoed input values).
- Do not include Python tracebacks in responses. Do not enable Starlette debug.

### 6.7 Dockerfile

- Multi-stage (`builder`, `test`, `runtime`), context `services/ai`.
- Base image pinned by digest; record it. Non-root runtime user (for example `app`, uid 10001).
- Builder installs the locked dependencies into a virtualenv; runtime copies only the venv and app
  source plus the lockfile metadata needed for inspection.
- `test` stage includes dev dependencies and runs `pytest`.
- Runtime: `PYTHONPATH=/app/src`, `WORKDIR=/app`, `EXPOSE 8000`,
  `CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]`.
- `HEALTHCHECK` using a Python one-liner against `http://127.0.0.1:8000/internal/v1/health`.
- `.dockerignore` excludes `.env*`, `__pycache__`, `.pytest_cache`, `.ruff_cache`, `.mypy_cache`,
  `.git`, tests results, and local virtualenvs.
- No secrets, build args with secrets, or `.env` in any layer.

---

## 7. Numbered steps

1. `git status --short` (read-only) and record it. If there are unexpected changes, stop.
2. `pnpm run verify:structure` (the T-001 verifier now tolerates generated directories) and confirm
   `STRUCTURE OK`.
3. Create `pyproject.toml` with pinned direct dependencies, `src` layout, Ruff, mypy, and Pytest
   configuration.
4. Create the settings skeleton with tests.
5. Create the FastAPI app factory, middleware, error handlers, health router, and readiness registry.
6. Write unit tests (§9).
7. Write the Dockerfile with `builder`, `test`, and `runtime` stages.
8. Build the test image and run Pytest inside it.
9. Build the runtime image, run it on `127.0.0.1:<free-port>`, and verify health/readiness/non-root.
10. Verify invalid configuration fails fast without printing the value.
11. Re-run `pnpm run verify:structure` and `git status --short`; confirm only allowed paths changed.
12. Write `reports/implementation/T-003.md`.
13. Stop. Do not start T-004.

---

## 8. Environment constraints

- Windows host with PowerShell 5.1 (PowerShell 7 not installed) and Docker Desktop with WSL2.
- All Python commands run inside the container; host Python is forbidden for this service.
- No GPU is required for this task. Do not pull a model.
- Do not require `make`, Bash-only scripts, or Unix-only paths.
- If Docker is unavailable, the container checks are `NOT RUN` and the task cannot be reported as
  fully passing.
- The repository has local Git commits but no remote. Do not commit or push.

---

## 9. Required tests

### Unit tests (Pytest, inside the container)

- `test_health.py`: 200, exact keys `status/service/version`, `Cache-Control: no-store`, no internal
  fields (env, hostname, stack, uptime, git).
- `test_readiness.py`: default registry → 200 `{status: ready}`; a registered failing check → 503
  `{status: not_ready}` with no exception text; a registered passing check → 200.
- `test_errors.py`: unhandled exception → 500 `E_INTERNAL`, generic message, request ID present, no
  traceback or exception text; unknown route → 404 with the error shape; validation error → 422 with
  field paths and no echoed input.
- `test_settings.py`: valid environment parses; invalid `app_env` raises and the message names the
  field but not the value (sentinel assertion); invalid timeout (non-positive) raises.
- `test_routes.py`: route inventory contains only the expected paths/methods (no docs/debug/job
  routes when disabled); request-ID generation/acceptance rules; response header present.

### Container checks

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
docker run --rm applysmart-ai:test

docker build -t applysmart-ai:dev -f services/ai/Dockerfile services/ai
docker run --rm -d --name applysmart-ai-dev -p 127.0.0.1:8001:8000 applysmart-ai:dev
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8001/internal/v1/health
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8001/ready
docker exec applysmart-ai-dev id -u        # must not be 0
docker inspect --format '{{.Config.User}}' applysmart-ai:dev
docker stop applysmart-ai-dev
```

Fail-fast check (container must exit non-zero and must not echo the sentinel):

```powershell
docker run --rm -e APPLYSMART_AI_APP_ENV=CANARY_INVALID_VALUE applysmart-ai:dev
# expect non-zero exit; output names app_env; CANARY_INVALID_VALUE must be absent
```

If port 8001 is occupied, choose another free port and record it.

### Structure regression

```powershell
pnpm run verify:structure
```

---

## 10. Acceptance criteria

1. The test image builds and `pytest` passes inside the container.
2. The runtime image builds; the container runs as a non-root user.
3. `/internal/v1/health` returns 200 with only `status`, `service`, `version`, and `no-store`.
4. `/ready` returns 200 when all checks pass and 503 without internal details when a check fails.
5. Invalid configuration fails fast, names the field, and never prints the value.
6. Error responses use the documented shape with a request ID and no stack traces or internals.
7. Only the health/readiness routes exist (no docs/debug/job/admin routes in the default config).
8. No Redis, queue, worker, model, LangGraph, prompt, or contract code was added.
9. No `.env`, secret, telemetry, or external service exists.
10. Dependencies and base image are pinned; a lockfile is committed to the working tree.
11. `pnpm run verify:structure` still passes.
12. No planning document was modified and no Git write command was run.
13. `reports/implementation/T-003.md` is complete and honest, with measured image size, build time,
    test count, and cold-start observation.

---

## 11. Privacy and security requirements

- No user or personal data is handled; the only dynamic output is health/readiness metadata.
- Do not log request bodies, headers, query strings, cookies, or environment values.
- Error responses never include tracebacks, file paths, hostnames, or configuration values.
- The internal API binds to the container network only; local publishing is `127.0.0.1` and is a
  development convenience, not a production exposure.
- No debug mode, interactive docs, or admin route in the default configuration.
- Base image and dependencies are pinned; the image contains no secrets.
- Readiness failure is reported without disclosing which secret or dependency is missing.
- Tests use sentinel values and assert they never appear in output.

Threats touched: TM-010/TM-011 (internal request validation), TM-013 (debug route inventory),
TM-020/TM-034 (log leakage), TM-031/TM-032 (supply chain). No privacy claim beyond this scope.

---

## 12. Performance and evaluation requirements

- **Evaluation gate:** N/A. No AI behavior, model, prompt, or dataset exists. Do not create an
  evaluation result or claim one.
- **Performance:** no latency or throughput target is claimed. Record:
  - Docker image size;
  - build time (test and runtime images);
  - Pytest duration and test count;
  - time from `docker run` to a successful `/internal/v1/health` (cold start, single observation);
  - host port used.
- Present these as measurements, not benchmarks or guarantees.

---

## 13. STOP conditions

Stop and report if:

- Docker is unavailable (continue only what can be done; report container checks `NOT RUN` and set
  the recommended status to `PARTIAL` or `BLOCKED`).
- A dependency requires an external host outside §5 or a credential.
- A new service, database, queue, model, or network boundary seems necessary.
- A planning document or contract would need to change.
- A secret, `.env` file, or real personal data is encountered.
- `pnpm run verify:structure` regresses.
- A test fails and cannot be fixed without weakening it.
- Host Python would be required.
- The task cannot be completed honestly in one session.

Report the blocker, evidence, options, and the decision needed. Do not guess.

---

## 14. Implementation report format

Write `reports/implementation/T-003.md`:

```markdown
# Implementation Report — T-003

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Versions pinned
- Python, base image digest, each direct dependency, lockfile tool

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Pytest - pass/fail, counts
- Container health/readiness - pass/fail
- Fail-fast - pass/fail, sentinel absent
- Structure verifier - pass/fail

## Evaluation gate
N/A - non-AI task. No evaluation result is claimed.

## Measurements
- Image sizes, build durations, test duration, cold-start observation, host port

## Privacy and security review
Routes, error handling, logging, bind addresses, container user, no secrets.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
Known gaps and recommended next tasks. Do not start them.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-004 is a separate task and is not authorized by this prompt.
