# T-014A — Native Windows Ollama provider integration and host bridge

**Status:** `READY`
**Type:** AI infrastructure (provider + networking), non-feature
**Dependencies:** T-004 (`VERIFIED`), T-005 (`VERIFIED`), T-014 (`VERIFIED`)
**Decisions:** D-009 (2026-12-14 amendment), D-016 (2026-12-14 amendment), D-040, D-012, D-017, D-018
**Evaluation gate:** Component evaluation only (provider/health/metadata determinism). No accuracy claim
and no benchmark in this task.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md` §3.1, §3.2, §3.3, §3.5, §3.7, §3.8, §6, §7.
2. `SPEC.md` NFR-SEC-005/006/007, NFR-EVAL-009/010, FR-INGEST-004, and §8.
3. `ARCHITECTURE.md` §10 (provider adapters, guardrails, candidates), §11, §16.1–§16.4 (topology, modes,
   native runbook), §17 (configuration).
4. `EVALS.md` §5.3 (metadata), §6.5–§6.6 (cold/warm, native Ollama), §11 (execution commands).
5. `PRIVACY.md` §6.4, §8.3 (native Ollama controls).
6. `THREAT_MODEL.md` TM-008–TM-014, TM-020, TM-048.
7. `DECISIONS.md` D-009 amendment, D-016 amendment, D-040, D-012.
8. `NOTES.md` T-014A, T-017, T-024, T-048.
9. `REVIEW.md` §8.5–§8.6.
10. `docker-compose.yml`, `infrastructure/README.md`, `scripts/dev.ps1`, `.env.example`.
11. `services/ai/src/config/settings.py`, `services/ai/src/models/{types,factory,ollama,mock,errors}.py`,
    `services/ai/tests/**`.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Make the owner's **native Windows Ollama** usable by the containerized AI service and the in-container
evaluation runner, without duplicating models, weakening Redis/web isolation, or making Ollama the
default:

1. a Compose **override** (Mode B) that attaches only `ai` (and later `worker`) to a dedicated
   non-internal bridge and resolves `host.docker.internal`;
2. validated provider settings (endpoint allowlist, context, output cap, health timeout);
3. Ollama provider capabilities needed for real-model work: health/connectivity, model presence and
   metadata (digest, quantization, parameters), context/generation options, engine timings, and explicit
   model unload for cold-start measurement;
4. `.env.example`, runbook, and README/EVALS alignment already written by the Manager — implement only
   what code/infra needs.

Mock stays the default. Mode A topology must remain byte-equivalent in behaviour.

---

## 3. Scope

### 3.1 Compose override (Mode B)

Create `infrastructure/compose/native-ollama.override.yml`, applied **only** as an extra `-f` file:

```powershell
docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml up -d
```

Required content:

- service `ai`: `extra_hosts: ["host.docker.internal:host-gateway"]`; networks **explicitly listed**
  (`backend`, `inference`, `host-inference`) so an override merge cannot silently drop one; environment
  `APPLYSMART_AI_INFERENCE_PROVIDER=ollama`,
  `APPLYSMART_AI_INFERENCE_BASE_URL=http://host.docker.internal:11434`,
  `APPLYSMART_AI_INFERENCE_MODEL=${APPLYSMART_AI_INFERENCE_MODEL:-}` (never hardcode a model);
- top-level network `host-inference` with `driver: bridge` (not internal), project-named
  (`applysmart-host-inference`), no published ports;
- **no** `inference-ollama`/`inference-vllm` service in this mode, no model pull, no volume, no host port;
- `redis` and `web` are untouched by the override;
- keep `read_only`, `tmpfs`, `security_opt`, limits, and healthchecks from the base file.

Do **not** modify the base `docker-compose.yml` semantics. If the base `networks` list form forces a
replacement, the explicit three-network list above must still yield the same runtime result; prove it
with the config assertions in §6.1.

**Evidence-driven exception:** first test whether `host.docker.internal` is reachable from `ai` while it
remains on the internal networks only (`docker compose run --rm ai ...` without the override network).
If it is reachable, do **not** add a non-internal network: document the finding, keep `ai` internal-only,
and adjust D-040's implementation note in the report (the decision's intent is native-engine access with
minimum isolation loss). If it is not reachable — the expected case — implement the bridge above.

### 3.2 Settings (`services/ai/src/config/settings.py`)

Add, with value-free validation errors and the existing alias style:

- `inference_context_tokens`: default `8192`, bounds `512..131072`;
- `inference_max_output_tokens`: default `2048`, bounds `1..8192`, and must be `<= inference_context_tokens`;
- `inference_health_timeout_seconds`: default `5`, bounds `1..60`.

Strengthen `inference_base_url` validation (when set):

- scheme must be `http`/`https`; no userinfo; no fragment/query;
- host must be in the allowlist `{host.docker.internal, 127.0.0.1, localhost, inference}`; anything else
  is a configuration error naming the variable only;
- the error message must never echo the URL.

Add the three names to `.env.example` in the AI section with purpose/format/default comments and
allowable bounds. Do not add any other variable.

### 3.3 Provider (`services/ai/src/models/`)

Extend the contract additively; do not break existing callers or tests:

- `ChatResponse` gains optional timing fields with defaults: `load_ms`, `prompt_eval_ms`,
  `generation_ms`, and a derived `tokens_per_second` (may be `None` when the engine omits timing).
- `OllamaProvider` constructor accepts `context_tokens`, `max_output_tokens`, `health_timeout_seconds`
  (all optional, from settings).
- Request payload `options` includes `num_ctx` (configured context) and `num_predict` (request value or
  configured cap, whichever is smaller). Keep `temperature`, `stream: false`, and the existing `format`
  behaviour.
- Parse Ollama's own `load_duration`, `prompt_eval_duration`, `eval_duration` (nanoseconds → ms) and
  compute tokens/second from `eval_count` and `eval_duration`; never invent values when absent.
- `async health() -> EngineStatus` using `GET /api/version` (timeout = health timeout) and
  `GET /api/tags` to report `{reachable, version, model_present}`. Missing model is **not** a
  configuration fix: never call `/api/pull`, never download.
- `async describe_model() -> ModelInfo` using `/api/tags` (digest) and `/api/show` (quantization level,
  parameter size, family/format). Return typed metadata; no raw bodies, no prompts.
- `async unload_model() -> bool` using `POST /api/generate` with `{model, keep_alive: 0}` and no prompt,
  so a benchmark can measure cold start. This must never delete a model.
- All methods: bounded timeouts, existing retry policy only for `chat`, sanitized errors (no URL,
  body, prompt, or exception text), and `aclose()` semantics unchanged.

`factory.create_provider(settings)` passes the new settings and stays the only construction path, so no
request/prompt field can influence the URL.

### 3.4 Out of scope

- No model calls in tests; no benchmark execution; no evaluation runner changes.
- No web/app changes; no job/worker code; no prompt registry.
- No automatic model pull, install, or Ollama service management.
- No firewall changes, no host configuration commands executed by code or tests.
- No vLLM implementation.

---

## 4. Allowed files

```text
docker-compose.yml                                  (only if a merge-safe network form is required)
infrastructure/compose/native-ollama.override.yml   (new)
infrastructure/README.md
scripts/dev.ps1                                     (optional `native` action only)
.env.example
services/ai/src/config/settings.py
services/ai/src/models/types.py
services/ai/src/models/ollama.py
services/ai/src/models/factory.py
services/ai/src/models/errors.py                    (only if a new typed error is required)
services/ai/tests/**
reports/implementation/T-014A.md
```

Nothing else. Do not touch `services/ai/evals/**`, `apps/web/**`, `packages/**`, `prompts/`,
`AGENTS.md`, `SPEC.md`, `ARCHITECTURE.md`, `EVALS.md`, `PRIVACY.md`, `THREAT_MODEL.md`, or `DECISIONS.md`.

---

## 5. Numbered steps

1. Run `git status --short` and record it (clean at HEAD `920ddcf`).
2. Add the override file and, only if required, a merge-safe network form in the base file.
3. Add the three settings with bounds and the base-URL allowlist; update `.env.example`.
4. Extend `ChatResponse` additively and implement context/output options, timings, health,
   model metadata, and unload in the Ollama provider.
5. Wire settings through the factory.
6. Optionally add a `native` action to `scripts/dev.ps1` that runs the two-file compose command.
7. Update `infrastructure/README.md` with the Mode B runbook (commands, firewall/`OLLAMA_HOST` steps,
   verification, troubleshooting, explicit "no pull" policy).
8. Write the tests in §6.
9. Run every command in §6 and capture exact output.
10. Confirm `git status --short` shows only allowed files.
11. Write `reports/implementation/T-014A.md` using §8.
12. Stop. Do not start T-017, T-024, or any other task.

---

## 6. Required tests

All Python runs inside the AI container. Tests are deterministic and offline (`httpx.MockTransport`); no
real Ollama call is required for the suite.

### 6.1 Compose and network isolation

```powershell
docker compose config
docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml config
docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml --profile ollama config
```

Assertions:

- Mode A config is unchanged: services `redis,ai,web`; exactly one published port `127.0.0.1:3000`;
  `backend` and `inference` `internal: true`; **no** `host-inference` network.
- Mode B config: `ai` has all three networks and `extra_hosts` `host.docker.internal:host-gateway`;
  `web` and `redis` do **not** have `host-inference`; no new published ports; `inference-ollama` still
  absent unless its profile is explicitly requested; no volumes added.
- Mode B + `--profile ollama` still validates (Mode C remains available but is not started by default).
- A scripted assertion (PowerShell) prints PASS/FAIL per bullet so a reviewer can rerun it exactly.

### 6.2 Settings and endpoint allowlist (Pytest)

- Defaults applied; each bound rejected above/below with a value-free error.
- `max_output_tokens > context_tokens` rejected.
- Accepted hosts: `host.docker.internal`, `127.0.0.1`, `localhost`, `inference`.
- Rejected: `evil.example`, `host.docker.internal.evil.example`, `http://user:pw@host...`, `ftp://...`,
  a URL with a query/fragment; error names only the variable and never the URL.
- `extra="forbid"` still rejects unknown `APPLYSMART_AI_*` variables.

### 6.3 Provider behaviour (offline, MockTransport)

- Payload includes configured `num_ctx` and the smaller of request/configured `num_predict`.
- Timings map from nanoseconds and `tokens_per_second` is computed; absent fields yield `None`, never 0.
- `health()` reports reachable/version/model_present for: model present, model absent, engine
  unreachable, timeout. Never raises for an unreachable engine (returns a status).
- `describe_model()` returns digest/quantization/parameter size from mocked `/api/tags` + `/api/show`;
  malformed bodies raise the existing sanitized provider error.
- `unload_model()` sends `{model, keep_alive: 0}` and no prompt; a 404 is a sanitized error.
- `chat()` still maps timeout/5xx/4xx exactly as T-014 requires; retries unchanged; no payload, URL, or
  exception text in any error.
- A structural test asserts the provider and factory never read a base URL from `ChatRequest` or prompt
  content (no such field exists; the factory is the only construction path).

### 6.4 Optional live connectivity (Mode B)

Run only if the owner's Ollama is reachable from Docker; otherwise record `NOT RUN` with the reason.

```powershell
docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml run --rm ai `
  python -c "import urllib.request,sys; print(urllib.request.urlopen('http://host.docker.internal:11434/api/version', timeout=5).status)"
```

Also record, without printing prompt text or model files: `/api/tags` model count, and whether the
configured model name exists. Do not pull a model.

### 6.5 Regression

```powershell
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src applysmart-ai:test /app/.venv/bin/pytest -q -p no:cacheprovider
docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai -e PYTHONPATH=/repo/services/ai/src applysmart-ai:test sh -c "/app/.venv/bin/ruff check --no-cache src tests; /app/.venv/bin/mypy --cache-dir=/tmp/mypy-cache src"
pnpm run verify:structure
```

- AI suite must report the previous 285 passed + 1 skipped plus the new tests.
- Web is unchanged: do not modify it; rerun web gates only if a web file changes.
- No image rebuild is required (no dependency change); if you believe one is required, stop and report.

---

## 7. Acceptance criteria

1. A Mode B override exists, starts **no** inference container, downloads **no** model, and publishes no
   new port.
2. Mode A config is unchanged: three services, one loopback binding, `backend`/`inference` internal, no
   host bridge.
3. In Mode B, only `ai` (and later `worker`) joins the non-internal bridge; `web` and `redis` do not.
4. `host.docker.internal` resolves in the AI container in Mode B (`extra_hosts` present).
5. Inference endpoint is validated against the allowlist, rejects userinfo/foreign hosts, and never
   echoes the URL.
6. Context, output cap, and health timeout are configurable with bounds; an invalid combination fails
   fast and value-free.
7. Provider exposes health, model metadata (digest/quantization/params), engine timings, tokens/second,
   and explicit unload; no field is invented when the engine omits it.
8. No request or prompt field can influence the inference URL; the factory is the only construction path.
9. No model pull, install, or service management exists anywhere in code or tests.
10. `.env.example` and `infrastructure/README.md` document Mode B, firewall/`OLLAMA_HOST` steps, and the
    no-pull policy; the runbook is PowerShell-compatible.
11. Offline provider/settings tests pass; existing AI suite (285 + 1 skipped + new), Ruff/mypy, and
    `pnpm run verify:structure` pass.
12. Live Mode B connectivity is either demonstrated or reported `NOT RUN` with a reason; a mock result is
    never presented as real-model evidence.
13. No benchmark, accuracy, latency, or cost claim is made; T-017 owns measurement.
14. Only allowed files changed; no Git write command ran.
15. `reports/implementation/T-014A.md` is complete and honest.

---

## 8. Report format

Write `reports/implementation/T-014A.md`:

```markdown
# Implementation Report — T-014A

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What changed and why, in 3–6 sentences.

## Modes and networking
Mode A/B/C commands, network membership matrix, merge behaviour evidence, isolation assertions.

## Configuration
New variables, defaults, bounds, allowlist rule, value-free error evidence.

## Provider capabilities
Health, metadata, timings, tokens/s, unload, context/output options; what is returned when data is absent.

## Files created or modified
- path — purpose

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Evaluation gate
Component: deterministic provider/settings tests with counts.
Workflow / AI end-to-end / real-model benchmark: N/A or NOT RUN (reason). No accuracy claim.

## Privacy and security review
Bridge exposure, what is/is not reachable, endpoint validation, logging, prompt locality, residual risk
(TM-048).

## Deviations from the task
None, or exact description and justification.

## Limitations, risks, and follow-ups
Firewall/`OLLAMA_HOST` owner steps, loopback-forwarder alternative, T-017 benchmark/cold-warm work,
T-024 worker attachment, PS7/Node22 debt.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-017, T-024, and all other tasks are not authorized by this prompt.
