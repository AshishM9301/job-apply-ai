# T-014 — Inference provider abstraction and deterministic mock

**Status:** `READY`
**Type:** Non-AI infrastructure (provider boundary; no model quality work)
**Dependencies:** T-003 (`VERIFIED`), T-007 (`VERIFIED`)
**Decisions required:** None. D-009 is accepted as modified by the owner (mock + Ollama now; vLLM deferred).
**Evaluation gate:** N/A for model quality. The mock is never evidence of model accuracy.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §4.2 (FR-JOB-009/010), §5.1 (NFR-PRIV-*), §5.2 (NFR-SEC-*), §5.3 (NFR-PERF-001/002),
   §5.4 (NFR-REL-001), §5.8 (NFR-EVAL-*)
3. `EVALS.md` §2, §5, §6, §10–§13
4. `ARCHITECTURE.md` §8 (LangGraph execution), §11 (inference architecture, provider contract,
   guardrails, model candidates)
5. `PRIVACY.md` §8 (inference privacy)
6. `THREAT_MODEL.md` §5.2, §5.3, §5.5
7. `DECISIONS.md` D-009, D-018, D-024, D-035
8. `NOTES.md` T-014
9. `REVIEW.md` §5
10. `reports/reviews/RV-004.md`, `RV-015.md`, `RV-018.md`

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Define one inference provider contract and implement:

- a deterministic, network-free **mock** provider for CI and UI development;
- an **Ollama** provider using its native chat API with JSON-schema structured output;
- a provider factory driven by typed configuration;
- typed, user-safe error mapping, bounded retries, usage/timing capture, and tests that never call a real model.

The **vLLM** adapter is deferred by D-009. The provider enum may keep `vllm` as a reserved value, but selecting it must raise a clear configuration error citing the deferral. Do not implement it.

No model selection, no live benchmark, no prompt content, no job execution.

---

## 3. Hard constraints

1. Tests must never contact a real inference server. Use `httpx.MockTransport` or an injected fake.
2. Do not log prompts, messages, model output, or response bodies. Log only provider, model, latency, token counts, retry count, and error code.
3. Do not include prompt text, model output, URLs with credentials, or exception text in error messages.
4. Do not add a dependency other than the authorized `httpx` runtime dependency (exact pin, already in the lock as a dev dependency).
5. Do not download model weights or start an inference server.
6. Do not edit planning documents or `prompts/`.
7. Do not run Git write commands.
8. Do not implement LangGraph, job execution, or tool workflows.
9. Do not weaken a test to avoid a fake transport.

---

## 4. Allowed paths

```text
services/ai/src/models/**
services/ai/src/config/**
services/ai/tests/**
services/ai/evals/**
.env.example
infrastructure/README.md
```

Nothing else. Do not modify `services/ai/src/api/**` (unless a one-line export is unavoidable; stop and report first), `packages/**`, `apps/web/**`, manifests, or the Dockerfile.

Manager authorization (2026-12-14): exact-pinned `httpx` as an AI runtime dependency; new inference settings may be added to the configuration contract and documented in `.env.example` and `infrastructure/README.md`.

---

## 5. Authorized network access

- PyPI/npm registry not needed for the Ollama adapter beyond the already-locked `httpx` (update the lockfile in the container with uv).
- No external host at test time. A live Ollama smoke test is optional and only on `127.0.0.1` if the owner has a model; otherwise report `NOT RUN`.

---

## 6. Required implementation

### 6.1 Provider contract

`services/ai/src/models/`:

```python
class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str

class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    response_schema: dict[str, Any] | None = None
    max_output_tokens: int = Field(gt=0, le=<documented bound>)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    timeout_ms: int = Field(gt=0)
    request_id: str

class Usage(BaseModel):
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int | None = None
    total_tokens: int | None = None

class ChatResponse(BaseModel):
    text: str
    usage: Usage
    model: str
    provider: Literal["mock", "ollama"]
    finish_reason: str | None
    latency_ms: float
    retries: int = 0

class ChatProvider(Protocol):
    name: str
    async def chat(self, request: ChatRequest) -> ChatResponse: ...
    async def aclose(self) -> None: ...
```

Rules:

- `messages` must be non-empty; reject empty content.
- `request_id` must match a safe opaque pattern (`^[A-Za-z0-9_-]{8,64}$`).
- No provider may mutate the request.
- `response_schema` is passed to the provider; schema validation of the output remains T-016's job. The provider only ensures the returned text is valid JSON when a schema was requested.

### 6.2 Typed errors

`services/ai/src/models/errors.py`:

```python
class ProviderError(Exception):
    code: str            # E_PROVIDER_TIMEOUT, E_PROVIDER_UNAVAILABLE, ...
    provider: str
    request_id: str
    retryable: bool
```

Subclasses: `ProviderTimeoutError`, `ProviderUnavailableError`, `ProviderResponseError`,
`ProviderConfigurationError`.

Messages are fixed, user-safe strings. Never include the prompt, output, URL, headers, HTTP body, or
exception text. Tests assert a sentinel prompt value is absent.

### 6.3 Deterministic mock provider

`services/ai/src/models/mock.py`:

- Fixture map keyed by a stable key (for example the last user message's first line or an explicit fixture ID) stored in JSON under `services/ai/src/models/fixtures/`.
- Same request → identical response text, usage, model, finish reason (latency may be 0).
- Usage derived deterministically (for example whitespace token counts), never random.
- Failure injection for tests: reserved keys such as `__mock_timeout__`, `__mock_unavailable__`,
  `__mock_malformed__` raise the corresponding typed errors.
- No network, no filesystem access at call time beyond the loaded fixtures.
- Clearly documented as non-quality evidence.

### 6.4 Ollama provider

`services/ai/src/models/ollama.py`:

- `httpx.AsyncClient` with a base URL from settings; timeout from the request (milliseconds converted to seconds).
- `POST /api/chat`:

```json
{
  "model": "<settings.inference_model>",
  "messages": [{"role": "...", "content": "..."}],
  "stream": false,
  "format": "<response_schema or \"json\">",
  "options": { "temperature": 0.0, "num_predict": 512 }
}
```

- Parse `message.content`, `model`, `done_reason`, `prompt_eval_count`, `eval_count`.
- `reasoning_tokens` is `None` unless the engine reports it.
- If `response_schema` was provided, `json.loads(content)` must succeed; otherwise raise
  `ProviderResponseError`.
- HTTP mapping:
  - timeout/connect timeout → `ProviderTimeoutError` (retryable);
  - connection error, 5xx → `ProviderUnavailableError` (retryable);
  - 401/403 → `ProviderConfigurationError` (not retryable);
  - 404 (model missing) → `ProviderConfigurationError` (not retryable);
  - other 4xx → `ProviderResponseError` (not retryable);
  - malformed JSON/body → `ProviderResponseError`.
- Never retry a 4xx or a malformed output.

### 6.5 Bounded retry policy

- `max_retries` from settings, default `0`, allowed `0..2`.
- Retry only timeout, connection error, and 5xx.
- Fixed short backoff (for example 200 ms × attempt), injectable/sleep-patched in tests.
- The response records `retries`.
- No unbounded loop.

### 6.6 Configuration

Extend `services/ai/src/config/settings.py`:

- `inference_model: str | None = None` — required when `inference_provider` is `ollama`.
- `inference_max_retries: int = Field(default=0, ge=0, le=2)`.
- `inference_retry_backoff_ms: int = Field(default=200, gt=0, le=5000)`.
- `vllm` selected → `ProviderConfigurationError` citing D-009 (or a settings validation error naming `inference_provider`).

Document the variables in `.env.example` and `infrastructure/README.md` with placeholder values only.

### 6.7 Factory

`services/ai/src/models/factory.py`:

```python
def create_provider(settings: Settings) -> ChatProvider
```

- `mock` → `MockProvider`
- `ollama` → requires `inference_base_url` and `inference_model`; otherwise a configuration error naming the fields.
- `vllm` → configuration error citing the owner deferral.

---

## 7. Numbered steps

1. `git status --short` (read-only) and record it.
2. `pnpm run verify:structure` baseline.
3. Add `httpx` to runtime dependencies and refresh `uv.lock` in the container.
4. Implement request/response types and typed errors.
5. Implement the mock provider and fixtures.
6. Implement the Ollama provider with `httpx.MockTransport`-friendly injection.
7. Implement the retry helper and factory.
8. Extend settings, `.env.example`, and `infrastructure/README.md`.
9. Write tests (§8).
10. Run the full command set in the container.
11. `pnpm run verify:structure` and `git status --short` again.
12. Write `reports/implementation/T-014.md`.
13. Stop. Do not start T-015 or T-013B.

---

## 8. Tests and commands

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
docker run --rm applysmart-ai:test
docker run --rm applysmart-ai:test sh -c ".venv/bin/ruff check .; .venv/bin/mypy"
pnpm run verify:structure
```

Required cases:

- **Contract parity:** the same protocol tests run against mock and Ollama (with a fake transport).
- **Mock determinism:** identical request twice → identical text/usage/model; different fixture key → different output.
- **Mock failure injection:** timeout/unavailable/malformed raise the typed errors.
- **Ollama success:** schema sent in `format`; text/usage/model/finish reason mapped.
- **Ollama errors:** timeout, connection error, 500, 401, 404, other 4xx, malformed JSON body, malformed model JSON when a schema was requested → correct typed errors.
- **Retry:** `max_retries=0` → one attempt; `max_retries=2` → at most three attempts on retryable errors; no retry on 4xx or malformed output; backoff sleep patched.
- **No leakage:** a sentinel prompt and a sentinel response never appear in error strings or captured logs.
- **Config:** model required for Ollama; `vllm` raises the documented deferral error; invalid retries rejected.
- **Factory:** correct provider per setting.
- **No real network:** the transport is always a mock; optionally assert that a real socket would fail.

Optional live smoke (only if an Ollama server is running locally): report `NOT RUN` otherwise. Never start a server or download a model.

---

## 9. Acceptance criteria

1. One provider contract is satisfied by mock and Ollama.
2. The mock is deterministic and network-free; it is explicitly not quality evidence.
3. Ollama requests include the JSON schema when given, and usage/timing are mapped.
4. Provider errors are typed, bounded, and leak no prompt, output, URL, or exception text.
5. Retries are bounded, only for retryable errors, and recorded.
6. `vllm` selection fails with a clear deferral message; no vLLM code exists.
7. Configuration validates; model/base URL required for Ollama; variables documented with placeholders.
8. No prompt/response logging.
9. All AI container tests pass; Ruff and mypy pass.
10. `pnpm run verify:structure` passes.
11. Only allowed paths changed; no Git write command ran.
12. `reports/implementation/T-014.md` is complete and honest with measured mock overhead.

---

## 10. Privacy and security requirements

- No external LLM API; only a self-hosted Ollama endpoint on a private/local address.
- Never log prompts, messages, completions, headers, or response bodies.
- Errors carry fixed codes and request IDs only.
- Base URLs are never printed with credentials (follow the T-004 URL sanitization rule).
- Model and engine versions are pinned; no auto-update.
- Tests use synthetic messages and sentinels; no real user data or secrets.
- No `.env` file is created or read; tests use monkeypatched environment variables.

Threats touched: TM-009, TM-020/TM-034, TM-031/TM-032.

---

## 11. Performance and evaluation requirements

- **Evaluation gate:** N/A. This task adds no AI behavior and makes no accuracy claim. The mock must not be used as model-quality evidence.
- Measure mock overhead: p50/p95 over at least 100 calls, recorded as a single local observation. No inference latency claim (T-017/T-048 own that).

---

## 12. STOP conditions

Stop and report if:

- A real model or GPU is required.
- `httpx` cannot be added as a runtime dependency.
- vLLM implementation is requested.
- A prompt or response would need to be logged to debug.
- A planning document or out-of-scope file would need to change.
- An existing test would need weakening.
- Docker is unavailable (report container checks `NOT RUN`).
- A secret or `.env` file is encountered. Do not open it.

---

## 13. Report format

Write `reports/implementation/T-014.md`:

```markdown
# Implementation Report - T-014

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Dependencies changed
- package, exact version, why authorized

## Provider contract
- types, error taxonomy, retry policy

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Contract parity - pass/fail
- Mock determinism/failure - pass/fail
- Ollama fake-transport cases - pass/fail
- Retry bounds - pass/fail
- Log/error sentinel - pass/fail
- Config/factory - pass/fail
- AI container suite - pass/fail, counts
- Ruff/mypy - pass/fail
- Structure verifier - pass/fail

## Evaluation gate
N/A - provider boundary only. The mock is not model-quality evidence.

## Performance
Mock overhead p50/p95 over 100 calls (single observation).

## Privacy and security review
No prompt/output logging, error sanitization, URL sanitization, no external API.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
...

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-015 and T-013B are separate tasks and are not authorized by this prompt.
