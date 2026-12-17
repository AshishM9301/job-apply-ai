# ARCHITECTURE.md — ApplySmart System Architecture

**Status:** DRAFT — awaiting owner approval (owner decisions D-042–D-045 recorded 2026-12-16)
**Version:** 0.2.0
**Date:** 2026-12-16
**Owner:** Manager
**Related:** `SPEC.md`, `EVALS.md`, `PRIVACY.md`, `THREAT_MODEL.md`, `DECISIONS.md`, `NOTES.md`

---

## 1. Scope and goals

This document defines the MVP architecture for ApplySmart: an anonymous, privacy-first AI career
toolbox. It covers service boundaries, data flow, contracts, execution, storage, deployment, and the
deliberate omissions that keep the system small enough to test.

### Goals

1. Let every tool work without an account.
2. Keep persistent personal data out of the server.
3. Make every AI workflow bounded, observable, cancellable, and testable.
4. Prevent fabricated professional claims.
5. Use the simplest topology that satisfies the requirements.
6. Run on one Windows development machine and one small production host.
7. Measure every AI capability against versioned datasets and explicit gates; never claim an
   unmeasured improvement.

### Non-goals for the MVP

- Horizontal scale beyond a single host.
- High availability or an SLA.
- Multi-region deployment.
- A public developer API.
- Real-time collaboration.
- Server-side user accounts or profiles.
- Durable workflow resumption after a worker crash.
- OCR, multilingual resumes, or scanned PDFs.

---

## 2. Critical evaluation of the README

The README is a product vision, not a validated architecture. The following table records where the
plan follows it, simplifies it, or defers it. Every deviation is tracked in `DECISIONS.md`.

| README proposal | Assessment | MVP plan |
|---|---|---|
| T3 Stack | T3 commonly implies NextAuth and Prisma. ApplySmart has no accounts and no persistent user database. Keeping both would add attack surface and unused infrastructure. | **T3 subset:** Next.js + TypeScript + tRPC + Tailwind + shadcn/ui. No NextAuth, no Prisma, no SQL database. |
| tRPC as the "public application API" | tRPC is a same-origin, TypeScript-first RPC layer, not a stable public API for third parties. Exposing it as a public contract would lock clients to generated types and couple them to internal procedures. | tRPC is **internal** to the web app. A versioned REST/OpenAPI public API is deferred until a real requirement exists. |
| Redis temporary job queue | A queue is justified: resume generation and full workflows exceed typical proxy timeouts, and cancellation/cleanup need a job record. A heavyweight queue (Celery/RQ) is not justified at this scale. | Redis Streams with one consumer group, explicit job records, TTL cleanup, and a single worker pool. Decision gate. |
| Ollama for development, Ollama or vLLM for production | Both expose usable APIs, but they differ in batching, structured-output enforcement, memory use, and operations. Choosing now without target hardware would be guesswork. | Provider abstraction with Ollama, vLLM/OpenAI-compatible, and deterministic mock adapters. Production choice is a benchmark gate (T-017). |
| LangGraph for AI orchestration | LangGraph adds value for conditional, multi-step flows (planner/generator/verifier, retrieval/generate/verify). It adds complexity for a single structured extraction. | Use LangGraph only for multi-step or conditional graphs. Simple extraction uses one structured call plus deterministic validators. |
| FAISS or in-memory similarity search | A single resume and job description produce a small evidence set. A vector database is unnecessary at this scale and adds a persistence/privacy surface. | Structured evidence selection plus lexical retrieval first. Embeddings only if an ablation shows measurable benefit. No vector database. |
| PDF.js | Good fit if used in the browser: the raw PDF never leaves the device, reducing server plaintext and upload attack surface. | Client-side text extraction; send only normalized text to the server. |
| Existing PDF service or client-side rendering | The referenced PDF service is an unlicensed Puppeteer HTML→PDF microservice. Server-side HTML rendering of user content creates SSRF/rendering risk and extra infrastructure. | Client-side PDF generation. Do not reuse the external service. |
| Qwen3 8B initial model | A reasonable candidate, not a validated choice. Accuracy, latency, structured-output reliability, and license terms must be measured. | Candidate model; selection via T-017 benchmark. |
| nomic-embed-text | Only needed if embeddings are used. | Deferred with embeddings. |
| 30-minute maximum retention | Matches data minimization, but the exact session TTL and cleanup guarantees need approval. | Raw input deleted at terminal state; results ≤30 min after terminal; configurable. |
| Anonymous sessions | Required, but the mechanism matters. Client-generated IDs or unsigned cookies are unsafe. | Server-side session records, high-entropy ID, signed HttpOnly cookie, ownership checks on every job. |
| Personal Vault in browser | Correct direction. A simple password-wrapped record store is sufficient; custom cryptography is not. | Argon2id + AES-256-GCM with a wrapped vault key, per-record HKDF keys, IndexedDB, no server involvement. Decision gate. |
| OAuth without ApplySmart accounts | Feasible in Phase 2, but Google OAuth, token storage, and email sending have significant security and policy implications. | Deferred. No server refresh-token persistence in the MVP. Separate design and security review. |
| Docker Compose deployment | Appropriate for a single-host, low-concurrency MVP. | Compose with mock, Ollama, and vLLM profiles; internal networks; only the edge publishes ports. |
| Three-service prior art (`gap-finder`) | Useful lessons: separate API from AI, worker queue, deterministic scoring, eval gate, delete-on-leave. But it uses hosted LLMs, Postgres/pgvector, local disk, and has no detected license. | Reuse ideas, not code. No external repository is copied until license and security review. |

### External repository inspection status (2026-12-13)

| Repository | Availability | Inspection | Constraint |
|---|---|---|---|
| `https://jobai.ashishmahto.com/` | HTTP 200 | Landing page only; not audited | Reference only. |
| `https://github.com/AshishM9301/job-apply-t3` | HTTP 404 | Unavailable | Cannot reuse or inspect. |
| `https://github.com/AshishM9301/pdf-service` | Public | README/metadata only; TypeScript Puppeteer service; no license detected | Do not copy. Reuse only after license and security review. |
| `https://github.com/AshishM9301/gap-finder` | Public | README/metadata only; Python/Next.js, Postgres/pgvector/Redis, hosted LLMs; no license detected | Architectural lessons only. Do not copy. |

No claim is made that these repositories are secure, compatible, or reusable.

---

## 3. System context

```mermaid
flowchart LR
    U[Anonymous user] -->|HTTPS| EDGE[Edge proxy / TLS]
    EDGE --> WEB[Next.js web app]
    WEB -->|internal HTTPS or HTTP on private network| AI[FastAPI AI service]
    AI --> Q[(Redis ephemeral)]
    AI --> W[Worker]
    W --> Q
    W --> INF[Self-hosted inference]
    W --> MEM[In-process retrieval / checkpoints]
    WEB --> Q
    U <-->|WebCrypto + IndexedDB| VAULT[Encrypted Personal Vault]
    U -->|client-side PDF.js / PDF render| FILES[Local files]
```

Key properties:

- The browser never talks directly to the AI service, worker, Redis, or inference.
- The vault never sends plaintext, passphrase, or keys to the server.
- The inference service has no public route.
- Redis holds only TTL-bound ephemeral data and is not persisted.

---

## 4. Container and service boundaries

```mermaid
flowchart TB
    subgraph Edge network
        PROXY[proxy]
        WEB[web<br/>Next.js + tRPC]
    end
    subgraph Backend network (internal)
        AI[ai<br/>FastAPI control plane]
        WORKER[worker<br/>Redis Streams consumer]
        REDIS[(redis<br/>no persistence)]
    end
    subgraph Inference network (internal)
        INF[inference<br/>Ollama or vLLM]
    end
    PROXY --> WEB
    WEB --> AI
    WEB --> REDIS
    AI --> REDIS
    WORKER --> REDIS
    AI --> INF
    WORKER --> INF
```

| Service | Owns | Must never |
|---|---|---|
| `proxy` | TLS termination, security headers, request size limits, routing | Parse business payloads, log bodies, or expose internal routes. |
| `web` | UI, anonymous session, public tRPC API, input validation, job submission/status proxy, vault (client-side only) | Import Python/LangChain/model code, read AI internal state directly, or store career data. |
| `ai` | Internal job API, job records, queue submission, result validation, metrics | Trust web cookies, expose a public port, or persist career data. |
| `worker` | Queue consumption, LangGraph execution, inference calls, cleanup of job-scoped state | Accept public traffic or write durable user data. |
| `redis` | Sessions, jobs, idempotency, rate counters, nonce cache, queue stream | Persist to disk, accept public connections, or hold long-lived data. |
| `inference` | Model serving, context/generation limits, concurrency limits | Be reachable from the internet or log prompts. |

### Boundary rules

1. The web app is the only public application surface.
2. The AI service is a private control plane. The worker is not an HTTP service.
3. The AI service does not read the session cookie. It receives a one-way session binding and
   verifies service-to-service authentication.
4. Redis is shared infrastructure, but keys are namespaced by owner and never cross-read:
   - Web-owned: `sess:*`, `rl:*`, `csrf:*`.
   - AI-owned: `job:*`, `session_jobs:*`, `idem:*`, `nonce:*`, `stream:*`.
5. The worker may call only the inference service in the MVP. No external network.
6. Vault code lives in `packages/encryption` and is client-only. It must not be imported by server
   code.
7. Evaluation code lives in `services/ai/evals` and may import production modules for measurement.
   Production modules must never import evaluation code, fixtures, or expected results.
8. Evaluation datasets and expected outputs are test assets, not application configuration. They are
   never bundled into the web app or exposed by an API.
9. The web app never calls an evaluation runner. Evaluation runs are operator-only CLI commands.

---

## 5. Request and job flow

### 5.1 Submit a tool request

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant W as Next.js / tRPC
    participant R as Redis
    participant A as FastAPI AI service
    participant Q as Redis Stream
    participant K as Worker
    participant I as Inference

    B->>W: POST job.create({tool, input, idempotencyKey})
    W->>W: Ensure session; validate Zod input; apply request-window limit
    W->>R: Stage daily quota rules without charging (D-046)
    W->>A: POST /internal/v1/jobs with opaque handle (signed)
    A->>A: Validate Pydantic input and binding
    A->>R: Atomically check idempotency and capacity, charge quotas, write job and enqueue
    A-->>W: 202 {jobId, status, expiresAt}
    W-->>B: {jobId, status: queued}
    K->>Q: XREADGROUP
    K->>R: Set running; load input
    K->>I: Structured call(s)
    I-->>K: Output + usage
    K->>K: Validate schema, evidence, claims
    K->>R: Write result; mark terminal; delete raw input
```

### 5.2 Poll status and fetch result

- `job.status` returns status, phase, progress, warnings, and a safe error.
- `job.result` returns the validated result only when `succeeded`; otherwise a typed error.
- Polling interval: 1 second with backoff to 3 seconds; no SSE in the MVP. This removes a streaming
  proxy and reconnect path while keeping progress visible.
- The web app never exposes prompts, model chain-of-thought, or internal state.

### 5.3 Cancel

- `job.cancel` sets `cancel_requested=1` and calls the internal cancel endpoint.
- Queued jobs transition directly to `cancelled`; the worker acknowledges/discards the stream entry.
- Running jobs check cancellation at node boundaries and before each model call.
- Cancellation is best-effort. A terminal result that races with cancel wins; the user sees the
  terminal state and can discard it.
- Cleanup runs for both outcomes.

### 5.4 Delete session

1. Web verifies the session cookie and CSRF/origin.
2. Web marks the session as revoked and deletes web-owned keys.
3. Web calls `POST /internal/v1/sessions/{binding}/purge`.
4. AI cancels active jobs, deletes job records, inputs, results, idempotency keys, and the session
   index.
5. Web clears the cookie.
6. If AI purge fails, web returns `partial` with a retry action and a clear explanation; TTL cleanup
   remains the backstop. The UI must not claim complete deletion until the purge is acknowledged.

---

## 6. Contracts

### 6.1 Schema pipeline

Pydantic v2 is the canonical source of truth for cross-boundary data.

```text
services/ai/src/schemas/*.py
        │  generate
        ▼
JSON Schema (versioned) + OpenAPI
        │  generate
        ▼
packages/contracts/src/generated/*.ts (Zod schemas + types)
        │  import
        ▼
apps/web (tRPC input/output validation)
```

Rules:

- Generated files are never hand-edited.
- CI regenerates and fails on drift.
- Every payload carries or is associated with a `schemaVersion`.
- Additive changes bump minor; breaking changes bump major and require a new task.
- Both sides validate; the web app does not trust the AI service, and the AI service does not trust
  the web app.
- Unknown fields are rejected (`extra="forbid"` / Zod `.strict()`).
- Contract fixtures are shared and tested on both sides.

### 6.2 Public tRPC surface (web only)

| Procedure | Input | Output | Notes |
|---|---|---|---|
| `system.health` | none | `{status, version}` | No internal details. |
| `session.ensure` | none | `{expiresAt}` | Creates/refreshes a session; sets cookie. |
| `session.delete` | `{confirm: true}` | `{status: "deleted" \| "partial", retryAfter?}` | Purges server-side data. |
| `job.create` | `{tool, input, idempotencyKey}` | `{jobId, status, expiresAt}` | Validates per-tool input. |
| `job.status` | `{jobId}` | `JobStatus` | Ownership enforced. |
| `job.result` | `{jobId}` | `JobResult` | Ownership enforced; terminal only. |
| `job.cancel` | `{jobId}` | `JobStatus` | Ownership enforced. |
| `job.list` | none | `{jobs: JobSummary[]}` | Optional; useful for session deletion UX. |

Rules:

- No mutations over GET.
- Same-origin/Origin and `Sec-Fetch-Site` checks for mutations.
- Rate-limit errors use a stable code and `retryAfterSeconds`.
- Unknown/foreign job IDs return `NOT_FOUND`, never `FORBIDDEN`, to avoid enumeration.

### 6.3 Internal FastAPI surface

All routes are under `/internal/v1`, bound only to the private network, and require:

```text
X-ApplySmart-Timestamp: <unix seconds>
X-ApplySmart-Nonce: <random 128-bit, base64url>
X-ApplySmart-Signature: HMAC-SHA256(secret,
    timestamp + "\n" + nonce + "\n" + method + "\n" + path + "\n" + sha256(body))
X-Request-ID: <opaque request id>
```

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness; no secrets, no dependency details. |
| `GET` | `/ready` | Readiness: Redis reachable; inference reachable if required. |
| `POST` | `/jobs` | Validate and enqueue a job. |
| `GET` | `/sessions/{binding}/jobs/{jobId}` | Status/result; the session binding is included in the signed path (D-046). |
| `POST` | `/jobs/{jobId}/cancel` | Request cancellation. |
| `POST` | `/sessions/{binding}/purge` | Delete all jobs for a session binding. |
| `GET` | `/metrics` | Internal metrics only; not exposed through the edge. |

Validation:

- Timestamp skew ≤ 30 seconds.
- Nonce stored in Redis with a 60-second TTL; duplicate nonce = replay, reject.
- Constant-time signature comparison.
- Body hash covers the raw bytes; JSON canonicalization is not required.
- Bind the session to the signed path or signed body for each job operation. Do not authorize a
  job using a session binding in an unsigned header. Internal paths are never logged.
- Service secret rotation is a deployment operation; old and new secrets may overlap briefly.

### 6.4 Job envelope

```json
{
  "jobId": "job_01JABCDEF...",
  "sessionBinding": "hmac-sha256-hex",
  "tool": "resume_analyzer",
  "schemaVersion": "1.0.0",
  "status": "running",
  "phase": "extracting",
  "progress": 40,
  "createdAt": "2026-12-13T10:00:00Z",
  "updatedAt": "2026-12-13T10:00:12Z",
  "terminalAt": null,
  "expiresAt": "2026-12-13T10:30:12Z",
  "warnings": [],
  "error": null
}
```

Terminal result envelope:

```json
{
  "jobId": "job_...",
  "tool": "resume_analyzer",
  "schemaVersion": "1.0.0",
  "result": {},
  "warnings": [],
  "usage": {
    "inputTokens": 0,
    "outputTokens": 0,
    "llmCalls": 0,
    "retries": 0,
    "durationMs": 0
  }
}
```

`usage` is returned to the client only in aggregate; it contains no prompt text.

### 6.5 Error taxonomy

| Code | HTTP-ish meaning | User message | Retry? |
|---|---|---|---|
| `E_INPUT_INVALID` | Invalid input | "Check the highlighted fields." | No |
| `E_INPUT_TOO_LARGE` | Limits exceeded | "This document is too large." | No |
| `E_UNSUPPORTED_DOCUMENT` | Scanned/encrypted/empty PDF | "Use a text-based PDF or paste the text." | No |
| `E_SESSION_EXPIRED` | Session missing/expired | "Your session expired. Start again." | No |
| `E_NOT_FOUND` | Unknown/foreign job | "This result is no longer available." | No |
| `E_RATE_LIMITED` | Quota/concurrency | "Too many requests. Try again shortly." | Yes |
| `E_INFERENCE_UNAVAILABLE` | Model server down | "The AI service is busy. Try again." | Yes |
| `E_SCHEMA_INVALID` | Model output invalid after repair | "The result could not be validated." | Yes, bounded |
| `E_UNSUPPORTED_CLAIM` | Verifier rejected output | "Some claims lacked evidence and were removed." | No (partial) |
| `E_CANCELLED` | User cancelled | "Cancelled." | No |
| `E_TIMEOUT` | Job/model timeout | "The request took too long." | Yes |
| `E_INTERNAL` | Unexpected | "Something went wrong." | Maybe |

Internal error details go to redacted logs and metrics, never to the client.

---

## 7. Job execution and queue design

### 7.1 Why asynchronous

- Resume Creator and full workflows can exceed 60 seconds.
- Proxies, browsers, and serverless-style timeouts are unreliable for long requests.
- Cancellation and cleanup need a durable-for-minutes record.
- Progress and queue visibility need a job identity.

### 7.2 Redis Streams

- Stream: `stream:jobs`.
- Consumer group: `ai-workers`.
- One worker pool, concurrency 1 by default, configurable.
- Entry: `{job_id}` only; the job record is the source of truth.
- Delivery:
  1. `XREADGROUP` claims a job.
  2. Worker marks `running`, sets a heartbeat/lease.
  3. Worker executes with a deadline.
  4. Worker writes the result, marks terminal, deletes raw input, and `XACK`s.
- Crash recovery:
  - `XAUTOCLAIM` pending entries older than the visibility timeout.
  - Delivery count > 2 → mark `failed` with `E_INTERNAL`, clean up, acknowledge.
  - No durable checkpoint resumption; the job fails and the user may retry.
- Queue depth and oldest pending age are metrics.

### 7.3 Job state machine

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running
    queued --> cancelled
    queued --> expired
    running --> succeeded
    running --> failed
    running --> cancelled
    running --> expired
    succeeded --> [*]: cleanup after TTL
    failed --> [*]: cleanup after TTL
    cancelled --> [*]: cleanup after TTL
    expired --> [*]: cleanup
```

Rules:

- `terminalAt` is set exactly once.
- Once terminal, status cannot change except to `expired` cleanup.
- Raw input is deleted at terminal transition.
- Result TTL starts at `terminalAt`.
- Cancellation after terminal is a no-op that returns the terminal state.

### 7.4 Retention and cleanup

| Data | Location | TTL / trigger |
|---|---|---|
| Session record | Redis | 12h idle, 24h absolute (proposed) |
| Raw job input | Redis | Deleted at terminal state; hard max 30 min |
| Job result | Redis | 30 min after terminal |
| Job metadata | Redis | 30 min after terminal |
| Idempotency key | Redis | 10 min |
| Nonce | Redis | 60 s |
| Rate counters | Redis | Request windows ≤1 h; daily quotas ≤24 h, UTC-aligned; expire at window end (D-042) |
| LangGraph checkpoints | Worker memory | Job lifetime only |
| Retrieval index | Worker memory | Job lifetime only |
| Browser vault | IndexedDB | User-controlled |
| Logs | Local host | Metadata only; proposed 7 days |
| Metrics | Local host | Aggregated; proposed 30 days |

Cleanup mechanisms:

1. Redis TTL on every ephemeral key (primary).
2. Terminal transition deletes raw input and indexes immediately.
3. A periodic sweeper removes orphaned keys, stale session indexes, and expired stream entries.
4. Session deletion purges all keys for the binding.
5. Redis persistence is disabled (`save ""`, `appendonly no`) and no volume is mounted.

### 7.5 Idempotency

- Index = HMAC(session binding, client idempotency key). Store the canonical tool-and-input hash
  with the record so reuse of the same key with changed input is detectable (D-046).
- If a job exists for the index, is not expired, and the canonical request hash matches, return it.
- If the index exists but the request hash differs, return `E_INPUT_INVALID` (key reuse).
- TTL: 10 minutes, shorter than result retention.
- The AI service enforces the same idempotency on internal submission to survive web retries.

### 7.6 Concurrency and quotas

- Global worker concurrency: 1 for the MVP; one GPU, one model.
- Per-session active jobs: 2 (default; `APPLYSMART_RATE_LIMIT_SESSION_ACTIVE`).
- Per-session daily jobs: 20 (default; `APPLYSMART_RATE_LIMIT_SESSION_DAILY`).
- Per-IP-bucket daily jobs: 100 (default; `APPLYSMART_RATE_LIMIT_IP_DAILY`); per-IP short-window
  request limit on public mutation/session paths: 120 requests per 60 s (defaults
  `APPLYSMART_RATE_LIMIT_IP_REQUESTS` / `APPLYSMART_RATE_LIMIT_IP_WINDOW`, window ≤1 h).
- Global daily submission cap hook: 1000 (default; `APPLYSMART_RATE_LIMIT_GLOBAL_DAILY`); queue-depth
  cap (T-024): configurable; above cap reject with `E_RATE_LIMITED`.
- IP buckets use keyed HMAC-SHA-256 with per-UTC-day derived subkeys, never raw IP persistence or
  logging (D-042). Session limits use the one-way session binding; IP limits use the daily HMAC
  bucket. Combined session/IP/global checks are atomic all-or-none; rejection returns HTTP 429 with
  safe `retryAfterSeconds`/`Retry-After`.
- Forwarding headers require both explicit trusted-proxy mode and verified ingress; validate the
  bounded `X-Forwarded-For` chain before selecting the configured hop from the right. Unverified
  ingress and malformed or missing input use the shared unknown bucket. T-050 must verify the
  edge-only ingress path and forwarding-header overwrite before enabling trust.
- IPv4 addresses bucket individually; IPv4-mapped IPv6 normalizes to IPv4; IPv6 buckets by /64
  prefix; shared NAT/CGNAT shares one bucket while per-session limits keep fairness.
- Limiter keys are short-lived Redis counters with TTL at window end (short windows ≤1 h; daily
  quotas ≤24 h aligned to UTC day); Redis has no persistence. Store outage fails closed with a safe
  retryable error. T-024's transaction alone charges job quotas on new admission. T-025 stages the
  three daily rules from T-010 in Redis and submits only the opaque handle over the signed internal
  API. See D-046 for the 60-second staging cap and purge behavior.
- Inference request timeout: 90 seconds per call; job deadline: 240 seconds; maximum 8 LLM calls
  per job (tool-specific budgets override downward).

---

## 8. LangGraph execution model

### 8.1 Where LangGraph is used

| Workflow | Pattern | LangGraph? |
|---|---|---|
| Resume analysis | One structured extraction + validators | No |
| JD analysis | One structured extraction + deterministic normalizer | No |
| Gap finder | Deterministic matching + conditional LLM for ambiguous pairs | Yes |
| Questionnaire | Exact retrieval → conditional generation → verification | Yes |
| Resume creator | Planner → generator → verifier → at most one repair | Yes |
| Cover letter | Retrieve → generate → verify | Yes |
| Email assistant (Phase 2) | Pattern matching with LLM fallback | Deferred |
| GitHub analyzer (Phase 2) | Bounded tool-calling agent | Deferred |
| Career assistant (Phase 3) | Orchestrator with reusable subgraphs | Deferred |

### 8.2 Runtime wrapper

Every graph runs through one wrapper that enforces:

- `recursionLimit` (proposed 12 super-steps).
- `maxLlmCalls` (proposed 8; tool-specific).
- `maxToolCalls` (0 in MVP).
- Per-node timeout and total job deadline.
- Cancellation checks at node boundaries and before each model call.
- No network tools; only pure/retrieval/tool adapters explicitly registered for that graph.
- Structured logging of node names, durations, and error codes—not state contents.
- In-memory checkpointer only (`MemorySaver` equivalent). No Redis/disk checkpoint in the MVP.

### 8.3 Bounded loops

- At most one repair cycle.
- No reflection loops, self-critique loops, or agent-to-agent chatter.
- A graph that exceeds a limit fails with `E_TIMEOUT` or `E_SCHEMA_INVALID`; it does not continue.
- Every transition is a function of validated state, not free-form model routing.
- The model may choose a label from an enum, but the code decides which node runs next.

### 8.4 State

- State contains only job-scoped, in-memory data.
- Never log state.
- Never persist state outside the worker process.
- On worker crash, the job fails. This is an accepted MVP trade-off; durable checkpoints are a
  privacy and complexity cost.

---

## 9. Structured outputs and validation

### 9.1 Pipeline

1. Assemble a prompt with a versioned system instruction, the schema, and delimited untrusted
   content.
2. Request a JSON-schema-constrained response where the provider supports it.
3. Parse and validate with Pydantic (`extra="forbid"`, enums, bounds, required fields).
4. Run deterministic semantic validators:
   - evidence IDs exist;
   - quoted support is present in the source;
   - factual fields match the source;
   - no unsupported claims;
   - counts/lengths respect constraints.
5. If validation fails, perform **one** repair call with only the validation errors and the invalid
   output, never with new user content.
6. If repair fails, return `E_SCHEMA_INVALID` or a partial result with explicit warnings.

### 9.2 Prompt assembly

- System instructions are fixed and versioned in `prompts`/registry, not user-editable.
- User content is wrapped in explicit delimiters with a "data, not instructions" rule.
- The model never receives secrets, internal URLs, tool credentials, or session identifiers.
- Prompt templates are stored in code/config with a version hash included in metrics.
- Token budgets are checked before the call; oversized input is chunked or rejected, never silently
  truncated mid-fact.

### 9.3 Evidence and claim ledger

```text
EvidenceItem {
  id: string                 // ev_<stable hash>
  sourceType: "resume" | "jd" | "answer" | "user_confirmed"
  sourceId: string
  locator: { page?, lineStart?, lineEnd?, charStart?, charEnd? }
  text: string
}

Claim {
  id: string
  text: string
  kind: "experience" | "skill" | "education" | "achievement" | "summary" | "other"
  evidenceIds: string[]
  status: "supported" | "unsupported" | "user_confirmed" | "unknown"
}
```

Rules:

- Every generated bullet, summary sentence, and cover-letter claim has a claim record.
- `supported` requires at least one evidence ID and a deterministic quote check.
- `user_confirmed` is allowed only from an explicit user action.
- `unknown` is displayed as a prompt for input, not as prose.
- The claim ledger is returned with the result and is available to the UI before export.

---

## 10. Retrieval

### 10.1 MVP approach

- Build an in-memory evidence set per job from the structured resume, JD, saved answers, and
  user-confirmed facts.
- Use deterministic selection:
  - exact skill/alias matching;
  - keyword/BM25 scoring over evidence text;
  - recency/relevance for saved answers;
  - requirement-to-evidence pairing by section and skill.
- The LLM receives only the selected evidence plus the task instructions, not the whole corpus.

### 10.2 Embeddings (ablation candidate, not excluded)

The owner (D-008, 2026-12-13) requires an ablation rather than a permanent exclusion:

- Baseline: structured evidence selection + BM25.
- Candidate strategies: exact structured, BM25, semantic embeddings, hybrid, and hybrid with
  reranking (only if justified).
- If adopted: self-hosted embedding model (candidates BGE-small, nomic-embed-text), vectors stored in
  process memory only, scoped to the job.
- Never persist embeddings, never share an index across sessions, cap corpus size and compute time.
- Compare against the lexical baseline on the same dataset and adopt only if measured improvements
  justify latency, memory, and cost.

No FAISS, pgvector, or external vector database in the MVP.

---

## 11. Inference architecture

```mermaid
flowchart LR
    W[Worker] --> P[Provider interface]
    P --> M[Mock provider<br/>CI / no GPU]
    P --> O[Ollama adapter<br/>dev default]
    P --> V[vLLM / OpenAI-compatible adapter<br/>production candidate]
    O --> G[GPU]
    V --> G
```

### Provider contract

```text
chat({
  messages,
  responseSchema?,
  maxOutputTokens,
  temperature: 0,
  timeoutMs,
  requestId
}) -> { text, usage, model, finishReason }
```

Adapters:

- **Mock:** deterministic fixtures keyed by tool + fixture ID; no network; used in CI and UI
  development.
- **Ollama:** native chat API with JSON-schema format; suitable for one developer and low
  concurrency. In local development it is the owner's **native Windows** service reached at
  `http://host.docker.internal:11434` (Mode B); a containerized Ollama is an optional deployment
  (Mode C). The adapter exposes health/model presence, model digest/quantization metadata, and Ollama's
  own timings (`load_duration`, `prompt_eval_duration`, `eval_duration`) so benchmark reports can
  distinguish cold-start from warm-model runs.
- **vLLM/OpenAI-compatible:** deferred by the owner (D-009, 2026-12-13) until benchmark results or
  production throughput requirements justify the operational complexity.

### Guardrails

- Model and revision pinned; no auto-update.
- Inference endpoint comes from validated configuration only: http(s), no userinfo, host restricted to
  an allowlist (`host.docker.internal`, `127.0.0.1`, `localhost`, `inference`). Prompts, tool arguments,
  and model output can never choose or modify a URL.
- Context window, max output tokens, and concurrency configured explicitly.
- Temperature 0 for extraction/verification; low temperature for generation.
- Disable model-side prompt/response logging.
- Do not expose the inference port.
- No external model APIs.
- GPU memory is treated as ephemeral but not guaranteed zeroized; document in `PRIVACY.md`.
- Benchmark gate (T-017) records hardware, model, quantization, engine version, concurrency, tokens,
  latency, and quality.

### Model candidates

Owner-approved benchmark candidates (D-009, 2026-12-13; D-043, 2026-12-16), not final selections:

- Chat: Qwen3 8B (initial benchmark candidate if available/compatible; not installed on the owner
  host as of 2026-12-16), Qwen2.5 7B (installed locally as `qwen2.5:7b`), Qwen2.5 3B.
- Embeddings: BGE-small, nomic-embed-text (deferred by D-008 unless an ablation justifies them).
- Independent judge: selection through calibration and benchmarking, preferring a different model
  family (OQ-023; Gemma 3 12B remains an older candidate, subject to hardware/calibration, not
  approved/installed).

The owner's initial evaluation host is the existing Windows PC with native Ollama 0.40.21 at
`http://127.0.0.1:11434` (`http://host.docker.internal:11434` from containers): Windows 11 Pro, Ryzen
5 5600X (6C/12T), 15.93 GB RAM, NVIDIA GeForce RTX 3060 12 GB. Observed installed models on
2026-12-16: `qwen2.5:7b` (4.7 GB), `qwen3-coder-32k:latest` (18 GB), `qwen3-coder:30b` (18 GB).
The 18 GB coder models exceed VRAM and are not preferred initial candidates. Do not auto-download
models; do not treat an initial candidate as the final production model.

Start with one primary runtime model. Multiple runtime models require measurable justification.
Final choice is benchmark-driven, not assumed. Real-model baselines are established before final
numerical thresholds are requested (D-044).

---

## 12. Evaluation architecture

Evaluation is a first-class subsystem, not a test folder bolted on at the end. The authoritative
methodology, datasets, metrics, thresholds, and reporting rules are in `EVALS.md`. This section
defines where evaluation lives, how it runs, and how it is isolated from production.

### 12.1 Placement and isolation

- Evaluation code lives in `services/ai/evals` and runs **inside the AI container** as an operator
  CLI. It is not an HTTP service and has no public route.
- Evaluation may import production modules (providers, validators, graphs) so it measures the real
  implementation.
- Production code must never import evaluation code, datasets, fixtures, gold labels, or runners.
- Datasets and expected results are not bundled into the web app, the AI image runtime entrypoint, or
  any API response.
- Evaluation artifacts that contain synthetic content stay inside the repository/host. No external
  evaluation SaaS or telemetry exporter.
- Evaluation runs use the same provider abstraction, so a change in the real inference path is
  measured by the same contract.

### 12.2 Layers and runners

```mermaid
flowchart TD
    DS[(Versioned datasets<br/>dev / heldout / adversarial / canary / regression)]
    DS --> CR[Component runner]
    DS --> WR[Workflow runner<br/>LangGraph state machine]
    DS --> ER[End-to-end AI runner<br/>raw user inputs]
    DS --> RR[Regression runner]
    DS --> AR[Adversarial/security runner]
    DS --> PR[Performance/cost runner]
    DS --> AB[Ablation runner A-E]
    CR --> EV[Evaluators]
    WR --> EV
    ER --> EV
    RR --> EV
    AR --> EV
    PR --> EV
    AB --> EV
    EV --> GATE[Gate registry<br/>thresholds + baseline + tolerance]
    GATE --> ART[reports/benchmarks<br/>JSON + Markdown]
    GATE -->|fail| BLOCK[Task BLOCKED / review FAIL]
```

| Runner | Input | Typical execution | Required evidence |
|---|---|---|---|
| Component | Dataset slice for one component | Fast mock in CI; real model for gates | Per-field metrics, n, CI |
| Workflow | Scripted graph scenarios + state assertions | Fast fake graph; real model for model-dependent nodes | Completion, transitions, retries, budgets, cleanup |
| End-to-end AI | Original raw inputs | Real model on GPU | Final quality, evidence, latency, tokens, cost |
| Regression | Fixed held-out/regression split | Fast subset in CI; real model at gates | Delta vs approved baseline |
| Adversarial/security | Injection, canary, cross-session, tool-abuse corpus | Fast + real-model injection subset | Zero unauthorized behavior, zero leakage |
| Performance/cost | Per-tool scenarios | GPU, repeated runs | P50/P95/P99, memory, tokens, cost |
| Ablation | Identical held-out set, strategies A–E | GPU, repeated runs | Measured benefit vs added cost |

### 12.3 Dataset lifecycle

1. Create or update a dataset with a dataset card (source, license, splits, record count, SHA-256,
   known limitations, intended use).
2. Validate schema, deduplicate, and check split disjointness.
3. Hash each split and record it in the gate registry.
4. Freeze `heldout`, `adversarial`, and `canary`; only additive, documented changes are allowed, and
   they require a new dataset version.
5. Add every confirmed defect as a `regression` case.
6. Never tune prompts, thresholds, or expected outputs against held-out or adversarial data.

### 12.4 Evaluation execution model

| Mode | Where | Model | Network | Purpose |
|---|---|---|---|---|
| Fast | CI and local | Deterministic mock | None | Block obvious regressions on every change |
| Real-model | GPU host | Pinned real model/engine/quantization | Local inference only | Mandatory quality gate |
| Ablation/performance | GPU host | Pinned real model | Local inference only | Architecture and cost decisions |

Fast runs are cheap and mandatory. Real-model runs are mandatory for `VERIFIED` on AI tasks and for
release. A missing real-model run is reported as `NOT RUN` and blocks verification; it is never
reported as a pass.

### 12.5 Gate registry and baselines

- Thresholds, regression tolerances, and approved baselines are version-controlled records.
- A baseline is identified by dataset version + split hash + model/engine/quantization + prompt and
  schema versions + hardware.
- A baseline is only comparable when all of those match, except the variable under test.
- Threshold changes require a recorded decision, justification, and a re-run on held-out data.
- Reports are written to `reports/benchmarks/` as Markdown plus machine-readable JSON.

### 12.6 Architecture comparison (A–E)

The ablation runner compares:

- A: single prompting.
- B: structured prompting.
- C: structured prompting + retrieval.
- D: LangGraph + retrieval.
- E: LangGraph + retrieval + verification.

All strategies use the same held-out dataset, model, quantization, engine, hardware, temperature,
and harness. An added component is adopted only when it improves the primary metric beyond the
confidence interval, introduces no blocking finding, and its latency/token/cost increase is
justified and within budget. Otherwise the simpler architecture ships.

### 12.7 What evaluation does not do

- It does not prove production accuracy for unseen real users.
- It does not replace browser end-to-end, accessibility, security, or privacy tests.
- It does not allow the same model to be the sole judge of its own output.
- It does not license a performance claim outside a reproducible report.

---

## 13. Personal Vault architecture (client-side)

```mermaid
flowchart TB
    P[Passphrase] --> KDF[Argon2id WASM in Web Worker]
    S[Random salt] --> KDF
    KDF --> KEK[Key-encryption key]
    KEK -->|AES-256-GCM unwrap| VK[Random 32-byte vault key]
    VK -->|HKDF per record| RK[Record key]
    RK -->|AES-256-GCM| C[Ciphertext record]
    C --> IDB[(IndexedDB)]
    H[Vault header<br/>salt, KDF params, wrapped key] --> IDB
```

Properties:

- The passphrase and keys never leave the browser.
- The vault key is random; changing the passphrase re-wraps it without re-encrypting records.
- Each record uses a key derived from the vault key and record identity, plus a random 96-bit nonce.
- AES-GCM AAD binds format version, record type, and record ID.
- Auto-lock clears key material from application memory (best-effort in JavaScript).
- Encrypted export/import uses the same format.
- No recovery key in the MVP unless approved (OQ-019).
- XSS is the dominant residual risk; strict CSP and dependency hygiene are required.

Detailed cryptography and parameters are in `PRIVACY.md`; the decision is D-010.

---

## 14. PDF pipeline

### Input

- Browser reads the file locally.
- PDF.js extracts text, page by page, with line reconstruction.
- Empty or near-empty text → `E_UNSUPPORTED_DOCUMENT` (likely scanned).
- Limits: file size, page count, character count; reject encrypted PDFs.
- Only normalized text and locators are sent to the server.

### Output

- The structured resume is rendered client-side to HTML/PDF.
- Text remains selectable; fonts are embedded or standard; reading order is logical.
- No server-side HTML-to-PDF rendering of user-controlled content in the MVP.
- The existing external Puppeteer service is not reused (unlicensed, additional attack surface).

---

## 15. Data model

### 15.1 Redis keys (ephemeral)

| Key | Type | Contents | TTL |
|---|---|---|---|
| `sess:{sid}` | hash | created, lastSeen, absoluteExpiry | 12h idle / 24h absolute |
| `rl:{scope}:{bucket}:{windowStart}` | string | integer rate/quota count; `scope` allowlist (`ip-request`, `ip-daily`, `session-daily`, `global-daily`), 64-hex HMAC/session bucket, integer window start | window end (short ≤1 h; daily ≤24 h aligned UTC day); D-042 |
| `job:{jobId}` | hash | job envelope, status, phase, error | terminal + 30m |
| `job:input:{jobId}` | string | validated input JSON | deleted at terminal; max 30m |
| `job:result:{jobId}` | string | validated result JSON | terminal + 30m |
| `session_jobs:{binding}` | set | job IDs | session lifetime |
| `idem:{binding}:{hash}` | string | job ID | 10m |
| `nonce:{nonce}` | string | "1" | 60s |
| `stream:jobs` | stream | job IDs | trimmed; consumer group |
| `stream:jobs:dead` | stream | failed job IDs (no payload) | 24h |

No key contains a raw session ID in the AI namespace. `sessionBinding` is HMAC-SHA256(secret,
session ID). No rate-limit key contains a raw IP address: IP buckets are HMAC-SHA-256 of the
canonical IP under a per-UTC-day derived subkey (D-042), and `rl:` keys expire at window end.

### 15.2 Browser vault (persistent, encrypted)

- IndexedDB database: `applysmart-vault`.
- Stores: `meta` (header), `records` (encrypted payloads).
- Record envelope: `{id, type, version, nonce, ciphertext, createdAt, updatedAt}`.
- Header: `{formatVersion, kdf, salt, wrappedKey, createdAt}`.
- No plaintext metadata beyond what is necessary to list record types/IDs. Record labels are
  encrypted.

### 15.3 Server persistent database

None. No Postgres, no Prisma, no SQLite, no file store, no object storage in the MVP.

---

## 16. Deployment

### 16.1 Compose topology

| Service | Image/build | Networks | Host port | Notes |
|---|---|---|---|---|
| `proxy` | Caddy/Traefik (production profile) | edge | 80/443 | TLS, headers, body limits. |
| `web` | `apps/web` | edge, backend | 127.0.0.1:3000 (dev only) | Next.js standalone; never joins the host bridge. |
| `ai` | `services/ai` | backend, inference; + `host-inference` in Mode B only | none | FastAPI; internal HMAC. |
| `worker` | `services/ai` (same image) | backend, inference; + `host-inference` in Mode B only | none | Consumer; no HTTP. |
| `redis` | pinned Redis | backend | none | Auth, no persistence, memory cap; never joins the host bridge. |
| `inference` | pinned Ollama or vLLM | inference | none | Mode C only; GPU; profile-selected. |

Networks:

- `edge`: proxy ↔ web.
- `backend`: web, ai, worker, redis. `internal: true`.
- `inference`: ai, worker, inference. `internal: true`; unused in Mode A/B.
- `host-inference`: **Mode B only**, `internal: false`, attached only to `ai`/`worker`, with
  `extra_hosts: host.docker.internal:host-gateway`. It exists solely to reach the owner's native
  Ollama on the Windows host. No host port is published by it and no other service joins it.

Only `proxy` publishes ports in production. In development, `web` may publish to `127.0.0.1:3000`.

### 16.2 Development modes

| Mode | Compose invocation | Purpose | GPU in Docker | Inference |
|---|---|---|---|---|
| A — Mock (default) | `docker compose up -d` | CI, tests, onboarding, UI work | No | Deterministic mock inside `ai`/`worker` |
| B — Native Ollama | `docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml up -d` | Local real-model development and real-model evaluation | No | Owner's native Windows Ollama at `host.docker.internal:11434` |
| C — Containerized inference (optional, future) | `--profile ollama` / `--profile vllm` | Deployment/benchmark alternative | Yes | `inference` service on the internal `inference` network |

Mode A is the default for tasks that do not require real model behavior and preserves the verified
T-005 isolation. Mode B never starts an inference container and never pulls a model. Mode C is not a
local-development requirement, and vLLM remains deferred by D-009.

### 16.3 Production hardening

- The edge proxy must overwrite client-supplied forwarding metadata with a sanitized chain. `web`
  ignores forwarding headers without verified ingress even if trusted-proxy mode is requested
  (`APPLYSMART_RATE_LIMIT_TRUST_PROXY`, hop count). The current Fetch adapter cannot establish this
  provenance; T-050 must prove that only the trusted edge can supply the chain, including on private
  networks, before enabling trust. `web` is never published directly in production (D-042).
- TLS 1.2+ (prefer 1.3), HSTS.
- Only the proxy publishes ports.
- Non-root containers, read-only root filesystems where possible, `no-new-privileges`.
- No Docker socket mount.
- `tmpfs` for `/tmp`; no persistent volumes except model cache (read-only or explicitly managed).
- Redis auth, `maxmemory`, no persistence, no volume.
- Secrets via Docker secrets or an environment file with restrictive permissions; never baked into
  images.
- Healthchecks and restart policies.
- Resource limits for web, ai, worker, redis.
- Logs to local stdout with rotation; no external shipping.
- Model weights pinned by digest; no auto-pull at runtime in production.

### 16.4 Local development (Windows)

- Docker Desktop with WSL2.
- GPU requires a compatible NVIDIA driver and WSL2 GPU support **only for Mode C**; Modes A and B need
  no GPU inside Docker. In Mode B the GPU belongs to the native Ollama process on Windows.
- Commands use `docker compose` directly; no `make`.
- Python tests run inside the `ai` container.
- `localhost` bindings only.

**Native Ollama (Mode B) runbook:**

1. Ollama is already installed on the Windows host; models are managed by it. Do not install a second
   instance and do not pull duplicate models.
2. Make Ollama reachable from the Docker bridge: set the user environment variable
   `OLLAMA_HOST=0.0.0.0:11434` (default `127.0.0.1` is not reachable from the container) and restart
   the Ollama service/tray app.
3. Restrict inbound TCP 11434 to the Docker Desktop/WSL adapter subnet with a Windows Firewall inbound
   rule. Do not open it to the LAN; do not change the firewall from tooling.
4. Verify from the host: `Invoke-WebRequest http://127.0.0.1:11434/api/tags`. Verify from the container:
   `docker compose ... exec -T ai python -c "import urllib.request; print(urllib.request.urlopen('http://host.docker.internal:11434/api/tags', timeout=5).status)"`.
5. Start Mode B with the override and the mock provider disabled:
   `APPLYSMART_AI_INFERENCE_PROVIDER=ollama`, `APPLYSMART_AI_INFERENCE_BASE_URL=http://host.docker.internal:11434`,
   `APPLYSMART_AI_INFERENCE_MODEL=<existing local model>`; no model is downloaded automatically.
6. Real-model evaluation runs the runner **inside** the `ai` container, so it uses the same path.

Loopback-only alternative (higher isolation, deferred): a host-side forwarder that listens on the
Docker gateway and proxies to `127.0.0.1:11434`, keeping Ollama off non-loopback interfaces.

Exact commands are established in T-005/T-014A and the runbook T-050.

---

## 17. Configuration

Configuration is environment-based and validated at startup. Names only; no values are recorded in
the repository.

| Variable | Purpose |
|---|---|
| `NODE_ENV` | Runtime mode |
| `APP_URL` | Public origin for cookies/CSRF |
| `SESSION_COOKIE_SECRET` | Cookie signing |
| `SESSION_IDLE_TTL_SECONDS` | Session idle expiry |
| `SESSION_ABSOLUTE_TTL_SECONDS` | Session absolute expiry |
| `REDIS_URL` | Redis connection |
| `REDIS_PASSWORD` | Redis auth |
| `AI_INTERNAL_URL` | Web→AI base URL |
| `AI_SERVICE_SECRET` | HMAC shared secret |
| `AI_REQUEST_SKEW_SECONDS` | Replay window |
| `JOB_RESULT_TTL_SECONDS` | Result retention |
| `JOB_MAX_TTL_SECONDS` | Hard job lifetime |
| `MAX_INPUT_CHARS` | Input limit |
| `MAX_PDF_PAGES` | Client-side PDF limit |
| `APPLYSMART_RATE_LIMIT_SESSION_DAILY` | Per-session daily job quota (default 20) |
| `APPLYSMART_RATE_LIMIT_SESSION_ACTIVE` | Per-session active-job cap (default 2) |
| `APPLYSMART_RATE_LIMIT_IP_REQUESTS` | Per-IP short-window request allowance (default 120) |
| `APPLYSMART_RATE_LIMIT_IP_WINDOW` | IP short-window duration (default 60s, max 1h) |
| `APPLYSMART_RATE_LIMIT_IP_DAILY` | Per-IP-bucket daily job quota (default 100) |
| `APPLYSMART_RATE_LIMIT_GLOBAL_DAILY` | Global daily submission-cap hook (default 1000) |
| `APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET` | HMAC-SHA-256 master generated from ≥32 CSPRNG bytes (required in production and for real-address bucketing; never logged) |
| `APPLYSMART_RATE_LIMIT_TRUST_PROXY` | Boolean, default false; enable only behind the trusted edge proxy boundary |
| `APPLYSMART_RATE_LIMIT_TRUSTED_PROXY_HOPS` | Integer 1–8, default 1; right-most `X-Forwarded-For` hop selection when trust mode is on |
| `APPLYSMART_AI_INFERENCE_PROVIDER` | `mock` (default), `ollama`, `vllm` (deferred) |
| `APPLYSMART_AI_INFERENCE_BASE_URL` | Inference URL; allowlisted host only (`host.docker.internal`, `127.0.0.1`, `localhost`, `inference`) |
| `APPLYSMART_AI_INFERENCE_MODEL` | Model identifier present in the local engine; never auto-downloaded |
| `APPLYSMART_AI_INFERENCE_TIMEOUT` | Per-call timeout |
| `APPLYSMART_AI_INFERENCE_CONTEXT_TOKENS` | Context window requested from the engine |
| `APPLYSMART_AI_INFERENCE_MAX_OUTPUT_TOKENS` | Generation cap per call |
| `APPLYSMART_AI_INFERENCE_HEALTH_TIMEOUT` | Health/connectivity probe timeout |
| `APPLYSMART_AI_INFERENCE_MAX_RETRIES` | Bounded retries for retryable failures |
| `APPLYSMART_AI_INFERENCE_RETRY_BACKOFF_MS` | Backoff per attempt |
| `WORKER_CONCURRENCY` | Job concurrency |
| `LOG_LEVEL` | Log verbosity |
| `METRICS_ENABLED` | Internal metrics |

Startup behavior: fail fast on missing/invalid required configuration; never print secret values;
print only variable names and validation results.

---

## 18. Observability

- Structured JSON logs: timestamp, level, service, request ID, job ID (opaque), tool, phase,
  duration, status, error code.
- Never log: input text, output text, prompts, cookies, session IDs, session bindings, tokens,
  passphrases, vault data, model messages, or raw IPs.
- Metrics: request count/latency, job count by status, queue depth, oldest pending age, LLM calls,
  tokens, retries, schema failures, cleanup lag, inference errors.
- Local-only metrics endpoint; no external APM/tracing.
- Log and metric retention are operator-configurable; defaults proposed in `PRIVACY.md`.
- A cleanup-lag metric is an operational safety signal; it must alert before TTL becomes the only
  defense.

---

## 19. Failure modes and recovery

| Failure | Behavior | Recovery |
|---|---|---|
| Redis unavailable | Web cannot create sessions/jobs; return 503. | Restart Redis; clients retry. No user data lost because none is persistent. |
| AI service unavailable | `job.create` fails with retryable error. | Restart AI; retry. |
| Worker crash | Pending job reclaimed; delivery >2 → failed and cleaned. | Retry job from scratch; no checkpoint resume. |
| Inference unavailable | Job fails `E_INFERENCE_UNAVAILABLE`; web remains usable. | Restart/load model; retry. |
| Queue full | Reject with `E_RATE_LIMITED` and retry-after. | Drain queue; adjust cap. |
| Invalid model output | One repair; then `E_SCHEMA_INVALID` or partial with warnings. | User retries; prompt/schema task if systemic. |
| Claim verification failure | Unsupported claims removed/flagged; result may be partial. | User reviews evidence; no silent pass. |
| Cancellation race | Terminal state wins; user sees it. | Discard result. |
| Cleanup lag | TTL still deletes; alert on lag. | Investigate sweeper/worker. |
| Contract drift | CI fails. | Regenerate contracts; never hand-edit. |
| Browser vault loss | Data is unrecoverable. | User restores encrypted export. |
| Session deletion partial | UI reports partial and offers retry. | AI purge retry; TTL backstop. |

---

## 20. Security architecture summary

| Boundary | Control |
|---|---|
| Internet → edge | TLS, HSTS, request size limits, rate limiting, security headers |
| Edge → web | Same-origin, secure cookies, CSRF/origin checks |
| Browser → vault | WebCrypto/WASM, strict CSP, no third-party scripts |
| Web → AI | Private network, HMAC + timestamp + nonce, body hash, request ID |
| Web/AI → Redis | Private network, auth, no persistence, TTL, namespaced keys |
| AI/worker → inference | Private network, no public port, pinned model, no prompt logging |
| Model output → app | Schema validation, evidence checks, no tool execution authority |
| Worker → external (Phase 2) | Egress allowlist, SSRF protection, human approval |

Full assets, attack scenarios, and tests are in `THREAT_MODEL.md`.

---

## 21. Deliberately omitted infrastructure

The following are **not** in the MVP. Each requires a new decision and task if introduced:

- PostgreSQL, Prisma, NextAuth, or any user/profile database
- S3 or object storage
- A vector database (FAISS, pgvector, Qdrant, etc.)
- Kubernetes or a service mesh
- Celery, RQ, or a separate message broker
- A separate public API service
- Server-side PDF rendering (Puppeteer/HTML→PDF)
- Durable LangGraph checkpoints
- External LLM APIs, external embeddings, analytics, APM, tracing, or crash reporting
- OCR
- WebSockets/SSE progress (polling is sufficient for the MVP)
- OAuth/Gmail/GitHub integrations

---

## 22. Open architecture questions

| ID | Question | Status / blocks |
|---|---|---|
| D-003 | Unified async job model approved? | Accepted; T-024 |
| D-004 | Redis Streams + single worker approved? | Accepted; T-024 |
| D-005 | In-memory-only checkpoints approved? | Accepted; T-026 |
| D-007 | Client-side PDF extraction/rendering approved? | Accepted; T-020, T-038 |
| D-008 | No embeddings/vector DB in MVP approved? | Accepted; T-032 ablation |
| D-009 | Inference engine/model/hardware | Provider plan accepted; initial local hardware/native Ollama D-043; final production model benchmark-driven (OQ-003/OQ-020); T-017 |
| D-010 | Vault cryptography parameters and no-recovery policy | Accepted; T-040/T-041 verified |
| D-017 | Session/retention periods | Development defaults accepted; legal review deferred (D-027) |
| D-036 | Evaluation thresholds and regression tolerances | Registry design accepted; numeric thresholds deferred until real-model baselines (D-044, OQ-028); T-013F |
| OQ-021 | Hashed IP buckets / IP rate limiting | Resolved D-042 (owner 2026-12-16); T-010 |
| OQ-023 | Judge model and budget | Open: select via calibration/benchmarking, prefer different family (D-044); T-013E |
| OQ-024 | Evaluation hardware and run frequency | Initial hardware resolved (owner PC + native Ollama, D-043); baselines/run frequency follow D-044 |
| OQ-025 | Human annotation capacity | Direction resolved: manageable human-reviewed calibration dataset + expansion plan (D-044) |
| OQ-028 | Approval of EVALS.md thresholds | Deferred until real-model baselines; proposed thresholds unapproved (D-044) |
| OQ-012 | Deployment jurisdiction | Deferred until local benchmarks (D-027) |
| OQ-013 | Git hosting | Private GitHub confirmed; owner configures remote (D-023); T-006A blocked until remote |
| OQ-014 | Project license | Apache-2.0 approved in principle subject to license compatibility checks (D-029) |

See `DECISIONS.md` for alternatives and rationale.
