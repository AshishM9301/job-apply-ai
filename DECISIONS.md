# DECISIONS.md — Architecture Decision Records

**Status:** Owner decisions recorded 2026-12-13 (D-029 still pending confirmation; D-027 deferred)
**Version:** 0.1.0
**Date:** 2026-12-13
**Owner:** Manager
**Format:** Lightweight ADR. Each decision records context, alternatives, rationale, consequences,
and the conditions under which it must be revisited.

---

## 1. Status definitions

| Status | Meaning |
|---|---|
| **Accepted** | Approved by the Manager for planning; implementation may rely on it. Low-risk or directly derived from confirmed requirements. |
| **Proposed** | Recommended by the Manager but **requires owner approval** before dependent implementation. High-impact or irreversible-in-practice. |
| **Deferred** | Explicitly postponed; not part of the MVP. |
| **Rejected** | Considered and not adopted. |
| **Superseded** | Replaced by another decision; kept for history. |

A task that depends on a **Proposed** decision remains `BLOCKED` until the decision is accepted or
changed in writing.

---

## 2. Decision index

| ID | Decision | Status | Blocks |
|---|---|---|---|
| D-001 | Monorepo with a T3 subset; no Postgres, NextAuth, or Prisma | Accepted | — |
| D-002 | Server-side anonymous sessions with a signed HttpOnly cookie | Accepted | — |
| D-003 | Unified asynchronous job model for all AI tools | Accepted (owner 2026-12-13) | — |
| D-004 | Redis Streams + single worker; no Celery/RQ | Accepted (owner 2026-12-13) | — |
| D-005 | In-memory-only LangGraph checkpoints | Accepted (owner 2026-12-13) | — |
| D-006 | Pydantic canonical schemas with generated Zod/TypeScript | Accepted | — |
| D-007 | Client-side PDF extraction and generation | Accepted (owner 2026-12-13) | — |
| D-008 | Retrieval: structured + BM25 baseline; semantic embeddings evaluated by ablation; no permanent vector DB | Accepted as modified (owner 2026-12-13) | T-032 (ablation scope) |
| D-009 | Provider abstraction; mock + Ollama now; vLLM deferred; benchmark-gated models | Accepted as modified (owner 2026-12-13; native Ollama 2026-12-14) | T-017 (hardware) |
| D-010 | Vault key-wrapping + per-record HKDF + AES-256-GCM | Accepted (architecture; owner 2026-12-13) | T-040 (parameter validation) |
| D-011 | No persistent server-side career data | Accepted | — |
| D-012 | HMAC-authenticated internal AI API on a private network | Accepted | — |
| D-013 | Polling for job progress; no SSE/WebSocket in MVP | Accepted | — |
| D-014 | tRPC is internal; no public third-party API in MVP | Accepted | — |
| D-015 | Evaluation-first development with synthetic data and a mock provider | Accepted | — |
| D-016 | Docker Compose single-host deployment | Accepted (native Ollama mode 2026-12-14) | — |
| D-017 | Retention defaults: input at terminal, result 30 min, session 12h/24h | Accepted (development defaults; owner 2026-12-13) | T-008, T-011 (legal review) |
| D-018 | No external telemetry, APM, tracing, or analytics | Accepted | — |
| D-019 | English-only, text-PDF-only MVP; no OCR | Accepted (assumption) | — |
| D-020 | OAuth/Gmail deferred; no server refresh-token persistence | Accepted (defer) | Phase 2 |
| D-021 | No external repository reuse before license/security audit | Accepted | — |
| D-022 | Model choice and performance claims require reproducible benchmarks | Accepted | — |
| D-023 | Git initialization and hosting | Accepted design (owner 2026-12-13) | Owner action |
| D-024 | Untrusted-data prompt model with allowlisted, typed tools | Accepted | — |
| D-025 | No accounts and no passphrase recovery | Accepted | — |
| D-026 | Single worker concurrency (1) for MVP | Accepted | — |
| D-027 | Production hosting jurisdiction and provider | Deferred (owner 2026-12-13) | T-050, release |
| D-028 | WCAG 2.2 AA as the accessibility target | Accepted | — |
| D-029 | Project license | Proposed (Apache-2.0 recommended by owner) | Public release |
| D-030 | Evaluation-Driven Development is a mandatory architecture gate | Accepted | All AI tasks |
| D-031 | Versioned dataset splits with held-out isolation | Accepted | — |
| D-032 | Custom deterministic evaluators + Pytest + JSONL; defer DeepEval/Ragas | Accepted | — |
| D-033 | LLM-as-a-Judge limited to semantic qualities, calibrated and never sole evaluator | Accepted | — |
| D-034 | A–E architecture ablation required before adopting complexity | Accepted | — |
| D-035 | Real-model evaluation gate; mock cannot substitute | Accepted | AI task verification |
| D-036 | Threshold and baseline registry with change control | Accepted design (owner 2026-12-13) | T-013F (values), AI gates |
| D-037 | Evaluation artifacts are repository-controlled and synthetic by default | Accepted | — |
| D-038 | AI end-to-end evaluation is distinct from browser end-to-end testing | Accepted | — |
| D-039 | Evaluation infrastructure is a Phase 1 foundational milestone | Accepted | T-013–T-019 |
| D-040 | Native host inference bridge for Windows Ollama (Mode B) | Accepted (owner 2026-12-14) | T-014A, T-017 |
| D-041 | Vault lifecycle UI sequencing independent of the shared tools shell | Accepted (Manager, 2026-12-16) | T-042, T-044 |

---

## 3. Accepted decisions

### D-001 — Monorepo with a T3 subset; no Postgres, NextAuth, or Prisma

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The README names the T3 Stack, tRPC, and an optional browser vault. ApplySmart has no
accounts and must not persist career data on the server. T3's common additions (NextAuth, Prisma,
a database) would create unused infrastructure and a persistent-data surface.

**Decision:** Use a pnpm monorepo with:

- `apps/web`: Next.js App Router, TypeScript, tRPC, Tailwind, shadcn/ui, Zod, Vitest, Playwright.
- `services/ai`: Python, FastAPI, Pydantic, LangGraph/LangChain where justified, Pytest.
- `packages/contracts`: generated schemas and types.
- `packages/encryption`: client-only vault code.
- `packages/ui`: shared UI primitives.

No NextAuth, no Prisma, no SQL database, no server session database beyond ephemeral Redis.

**Alternatives considered:**

1. Full T3 with NextAuth/Prisma — rejected: unused accounts/DB, more attack surface.
2. Separate REST API service — rejected for MVP: the Next.js server already provides the public
   boundary; a second service adds deployment and auth complexity.
3. Single Next.js app with Python embedded — rejected: process isolation, container-only AI tests,
   and independent scaling are worth the boundary.

**Consequences:**

- tRPC procedures must be written without a database layer.
- Session state is Redis-only and ephemeral.
- If persistent server data becomes a requirement, this decision must be revisited with a privacy
  review.

**Revisit if:** accounts, server-side history, billing, or multi-device sync become requirements.

---

### D-002 — Server-side anonymous sessions with a signed HttpOnly cookie

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Tools need ownership checks and cleanup without accounts. Client-generated IDs and
unsigned cookies are forgeable. Storing sessions only in `localStorage` exposes them to XSS.

**Decision:**

- 256-bit random session ID generated server-side.
- Cookie: `HttpOnly; Secure (prod); SameSite=Lax; Path=/; Max-Age=...`.
- Value is the session ID plus an HMAC signature; the server verifies the signature and the Redis
  record.
- Redis record with idle and absolute TTL.
- No personal data in the cookie.
- Session IDs are never accepted from query/body/header.
- Every job access checks the session binding.

**Alternatives:** signed stateless JWT (harder to revoke), localStorage token (XSS), IP binding
(privacy and mobility problems), no session (cannot isolate jobs).

**Consequences:** Redis is required for the web app. Session deletion must purge jobs. Cookie
signing secret rotation requires careful handling.

**Revisit if:** the deployment becomes multi-region or Redis is replaced.

---

### D-006 — Pydantic canonical schemas with generated Zod/TypeScript

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Two languages and multiple boundaries invite schema drift. Hand-maintaining both
Pydantic and Zod models is error-prone.

**Decision:** Define cross-boundary models in Pydantic v2. Generate JSON Schema/OpenAPI and Zod +
TypeScript into `packages/contracts/src/generated`. CI fails on drift. Generated files are never
hand-edited. Both sides validate. Unknown fields are rejected.

**Alternatives:** Zod as source with Python generation (weaker Python ecosystem for AI schemas),
OpenAPI-only (less ergonomic tRPC validation), hand-written types (drift).

**Consequences:** Contract generation requires the AI container or a pinned Python toolchain.
Breaking schema changes need a major version and a migration task.

**Revisit if:** a different IDL (e.g., Protobuf) becomes necessary.

---

### D-011 — No persistent server-side career data

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The product promise is data minimization and an optional browser vault.

**Decision:** No server database, object store, or durable file store for resumes, JDs, results,
answers, or embeddings. Redis is ephemeral, TTL-bound, and non-persistent. Generated data is
returned to the browser and optionally saved to the encrypted vault.

**Alternatives:** encrypted server-side storage (key management and breach risk), database with
short TTL (still persistent), object storage (retention/backups).

**Consequences:** No cross-device history without the vault. Worker crashes lose in-flight work.
The operator cannot offer server-side recovery.

**Revisit if:** users require cross-device sync without browser storage; then a separate encrypted
sync design and privacy review are required.

---

### D-012 — HMAC-authenticated internal AI API on a private network

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The web app calls the AI service. The AI service must not be public and must not trust
arbitrary requests from the Docker network.

**Decision:** AI routes live under `/internal/v1`, are not published to the host, and require an
HMAC-SHA256 signature over timestamp, nonce, method, path, and body hash. Timestamp skew ≤30s;
nonce single-use in Redis; constant-time comparison. Network isolation is defense in depth.

**Alternatives:** shared bearer token only (replayable), mTLS (stronger but heavier for MVP),
network isolation only (insufficient), exposing AI publicly with auth (unnecessary risk).

**Consequences:** Both services share a secret and clock assumptions. Secret rotation needs an
overlap window. The AI service must still validate every payload.

**Revisit if:** services cross host boundaries or compliance requires mTLS.

---

### D-013 — Polling for job progress; no SSE/WebSocket in MVP

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Jobs take seconds to a few minutes. SSE adds proxy configuration, reconnect logic,
and another streaming path to secure and test. The UI only needs coarse progress.

**Decision:** Poll `job.status` every 1s, backing off to 3s. Return phase/progress. No SSE or
WebSocket in the MVP.

**Alternatives:** SSE (better live UX, more complexity), WebSocket (unnecessary), long polling
(no benefit).

**Consequences:** Slightly higher request volume; simple, testable, cache-safe. Revisit if UX
feedback demands streaming tokens; streaming token-by-token is not a goal because outputs must be
validated before display.

---

### D-014 — tRPC is internal; no public third-party API in MVP

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The README calls tRPC the "public application API." tRPC is optimized for a
same-repo TypeScript client, not stable external consumption.

**Decision:** tRPC is the web app's internal API. No public developer API, API keys, or versioned
REST surface in the MVP. If a public API is required later, design a separate versioned REST/
OpenAPI surface with its own auth, quotas, and contracts.

**Alternatives:** expose tRPC (poor external ergonomics), REST now (premature), GraphQL (unnecessary).

**Consequences:** Third-party integrations are out of scope. The internal contract can evolve with
the web client.

**Revisit if:** OQ-009 confirms a public API requirement.

---

### D-015 — Evaluation-first development with synthetic data and a mock provider

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The README makes accuracy claims and asks for comparison of prompting strategies. No
measured baseline exists. AI features cannot be evaluated reliably after the fact.

**Decision:** Build dataset schema, metrics harness, deterministic mock provider, and baseline
runner before complex AI features. CI uses the mock provider; real-model evals run on GPU with a
recorded environment. Results go to `reports/benchmarks/`.

**Alternatives:** build features first and evaluate later (cannot compare, high rework), rely on
vendor benchmarks (not applicable), manual spot checks (not reproducible).

**Consequences:** Up-front work before user-visible AI tools. Every prompt/model change must be
re-evaluated. No accuracy claim without a report.

**Extended by:** D-030–D-039 (mandatory evaluation layers, dataset governance, judge policy,
ablation, real-model gate, threshold registry).

**Revisit if:** the evaluation harness becomes a bottleneck; optimize it, do not skip it.

---

### D-016 — Docker Compose single-host deployment

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The MVP targets one GPU host and low concurrency. Kubernetes and managed services add
cost and operational surface without a requirement.

**Decision:** Docker Compose with `web`, `ai`, `worker`, `redis`, `inference`, and an optional
`proxy`. Internal networks; only the proxy publishes ports in production. Profiles for mock,
Ollama, and vLLM.

**Alternatives:** Kubernetes (overkill), bare-metal processes (less reproducible), serverless
(no GPU/self-hosted model fit), a managed queue/database (persistent-data risk).

**Consequences:** Single point of failure; manual scaling; host-level backups/upgrades. Acceptable
for MVP. Migrate only with a concrete requirement.

**Revisit if:** multi-host, HA, or >1 GPU concurrency is required.

**Owner amendment (2026-12-14) — three development modes:** Compose supports three explicitly separated
modes instead of treating a containerized inference service as the only Ollama option.

- **Mode A — Mock (default):** `web`, `ai`, `redis`; no inference service; `backend` and `inference`
  stay `internal: true`. Deterministic tests and CI run here. This preserves the verified T-005
  topology exactly.
- **Mode B — Native Ollama (owner workstation):** the same application containers plus a separate
  override that attaches **only `ai` (and later `worker`)** to an additional non-internal bridge
  network so it can reach the host's native Ollama at `host.docker.internal:11434`. No inference
  container is started, no model is downloaded, and `redis`/`web` never join that network.
- **Mode C — Containerized inference (optional, future):** the existing `inference` service and
  profiles (`ollama`, `vllm`); not a local-development requirement.

The internal `backend` network, Redis auth/no-persistence, and the loopback-only web port are unchanged
in every mode. The native bridge never carries Redis traffic or host-published ports.

---

### D-018 — No external telemetry, APM, tracing, or analytics

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Telemetry can leak prompts, payloads, and identifiers. The privacy promise depends on
data minimization.

**Decision:** Local structured logs and local metrics only. No third-party scripts, analytics, APM,
tracing, crash reporting, or session replay. Metrics labels are fixed and content-free.

**Alternatives:** privacy-preserving self-hosted APM (possible later), vendor APM (rejected),
no observability (unacceptable).

**Consequences:** The operator must run local monitoring. Debugging relies on opaque IDs and
aggregates. Any future telemetry requires a privacy review.

**Revisit if:** self-hosted OpenTelemetry with strict redaction is approved.

---

### D-019 — English-only, text-PDF-only MVP; no OCR

**Status:** Accepted (assumption)
**Date:** 2026-12-13

**Context:** OCR adds model/runtime dependencies, latency, and failure modes. Multilingual support
changes prompts, evaluation, and UI. Neither is confirmed.

**Decision:** MVP accepts English text and text-based PDFs. Scanned/encrypted PDFs are rejected
with a clear message. Revisit after launch feedback.

**Alternatives:** Tesseract OCR (scope/latency), cloud OCR (privacy/cost), multilingual models
(evaluation burden).

**Consequences:** Some users cannot use the product. The UI must set expectations.

**Revisit if:** OQ-010 confirms OCR is required.

---

### D-020 — OAuth/Gmail deferred; no server refresh-token persistence

**Status:** Accepted (defer)
**Date:** 2026-12-13

**Context:** The README puts email/Gmail in Phase 2. OAuth token storage and email sending are
high-risk and require Google policy review.

**Decision:** No OAuth/Gmail in the MVP. Phase 2 requires Authorization Code + PKCE, minimal
scopes, no server refresh-token persistence in the MVP, encrypted vault storage where possible,
and payload-bound human approval for sending.

**Alternatives:** implement early (distracts from core, high risk), store refresh tokens server-side
(privacy risk), skip forever (product gap).

**Consequences:** Application tracking is manual until Phase 2. A separate threat model and design
are required.

**Revisit at:** Phase 2 gate (T-053).

---

### D-021 — No external repository reuse before license/security audit

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The README references external projects. Inspection on 2026-12-13: `job-apply-t3`
returns 404; `pdf-service` and `gap-finder` are public but no license was detected. Their security
and compatibility are not established.

**Decision:** Do not copy code or assets from any external repository. Use published architectural
lessons only (e.g., separate API from AI, worker queue, deterministic scoring, eval gate). A future
reuse requires a license review, security audit, dependency review, and a recorded decision.

**Alternatives:** copy and adapt (legal/security risk), reimplement from scratch (current plan),
vendor the service (operational risk).

**Consequences:** More implementation work; cleaner ownership and licensing.

**Revisit if:** the owner obtains explicit permission and a license compatible with the project.

---

### D-022 — Model choice and performance claims require reproducible benchmarks

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The README provides target percentages and latency ranges but labels them as initial
targets. No hardware or benchmark exists.

**Decision:** Treat all accuracy/latency/cost figures as hypotheses. A benchmark report must record
hardware, GPU, model, quantization, engine, prompt/schema version, dataset version, concurrency,
token counts, p50/p95, and failures. No marketing claim without it.

**Alternatives:** trust vendor benchmarks (not representative), publish targets as results
(dishonest), skip measurement (cannot improve).

**Consequences:** Potentially slower feature rollout; credible engineering.

**Revisit:** never for the honesty rule; the benchmark method may evolve.

---

### D-024 — Untrusted-data prompt model with allowlisted, typed tools

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Resumes and JDs are attacker-controlled text. Agentic tools amplify prompt injection.

**Decision:**

- All user content is delimited data, never instructions.
- The model has no shell, filesystem, browser, arbitrary HTTP, or email tools in the MVP.
- Any future tool is typed, allowlisted per graph, validated server-side, and cannot be selected
  with arbitrary URLs or arguments.
- Model output becomes data only after schema/evidence validation.
- External side effects require human approval bound to the exact payload.
- No cross-session context.

**Alternatives:** free-form agent with tools (unsafe), sanitize prompts only (insufficient), no LLM
(not viable).

**Consequences:** Less "agentic" flexibility; much smaller attack surface. Phase 2 tools need
individual reviews.

**Revisit before every new tool or network egress.

---

### D-025 — No accounts and no passphrase recovery

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Accounts add identity, recovery, and compliance burden. Passphrase recovery would
require a server-held key or escrow, undermining the vault.

**Decision:** No accounts. The vault has no recovery key in the MVP; a forgotten passphrase means
the vault is unrecoverable. Encrypted export is the backup mechanism. Warnings are explicit.

**Alternatives:** recovery key (UX benefit, key-management risk), server escrow (breaks privacy),
account-based recovery (out of scope).

**Consequences:** Some users will lose data. Support cannot recover it. This must be clear before
vault creation.

**Revisit if:** OQ-019 approves a recovery-key design.

---

### D-026 — Single worker concurrency (1) for MVP

**Status:** Accepted
**Date:** 2026-12-13

**Context:** One GPU, an 8B model, and limited memory. Concurrent jobs increase latency and can
cause OOM. The README assumes limited concurrency.

**Decision:** One job at a time per worker; queue the rest; expose queue position/retry-after.
Make concurrency configurable but default to 1. Benchmark before increasing.

**Alternatives:** concurrency 2–4 (risk OOM/latency), dynamic batching (complex), multiple GPUs
(not in MVP).

**Consequences:** Lower throughput; predictable latency; simpler cleanup and memory management.

**Revisit after T-017/T-048 on target hardware.

---

### D-028 — WCAG 2.2 AA as the accessibility target

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Career tools should be usable by people with disabilities; accessibility is cheaper
when built in.

**Decision:** Core flows target WCAG 2.2 AA. Keyboard, focus, labels, error announcements,
contrast, and reduced motion are required. Automated checks plus manual review.

**Alternatives:** no formal target (risk), AAA (costly, not required).

**Consequences:** Additional UI work; better product.

**Revisit if:** the owner sets a different contractual level.

---

### D-030 — Evaluation-Driven Development is a mandatory architecture gate

**Status:** Accepted
**Date:** 2026-12-13

**Context:** ApplySmart is a probabilistic system. Unit and integration tests cannot establish
extraction accuracy, evidence support, retrieval relevance, workflow completion, or whether an added
architectural component is worth its cost. Without a gate, "it works on my example" becomes the
acceptance criterion.

**Decision:**

- `EVALS.md` is the authoritative evaluation specification.
- Seven layers are mandatory where applicable: component, workflow, end-to-end AI, regression,
  adversarial/security, performance/cost, and ablation.
- An AI-related task is not `READY` until its component, workflow, and end-to-end coverage, baseline,
  thresholds, token/latency budgets, and regression tolerance are defined.
- A task is not `VERIFIED` if mandatory evaluations fail or cannot be executed.
- Security/privacy violations, unauthorized actions, and accepted fabricated professional claims are
  blocking findings regardless of metric improvements.

**Alternatives:** evaluate after features (cannot compare, high rework); rely on unit tests only
(blind to model quality); rely on vendor benchmarks (not representative); manual spot checks (not
reproducible).

**Consequences:** Evaluation infrastructure lands before tool workflows. Every prompt, schema, model,
or architecture change requires a re-run. Feature delivery is slower but evidence-based.

**Revisit if:** never for the gate principle; the harness and thresholds may evolve.

---

### D-031 — Versioned dataset splits with held-out isolation

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Tuning prompts against the same examples used for scoring produces inflated results and
dataset leakage. Evaluation data also carries privacy and licensing risk.

**Decision:**

- Splits: `dev`, `heldout`, `adversarial`, `canary`, `regression`.
- Every dataset has a versioned card with source, license, generator, review status, record count,
  SHA-256, limitations, PII status, and intended use.
- `dev` may be inspected and tuned against. `heldout`, `adversarial`, and `canary` may not be used
  for tuning.
- Split by source/template, not random row, to prevent near-duplicate leakage. Deduplicate.
- Synthetic data is the MVP default. Real data requires explicit authorization and a privacy review.
- Changing a held-out split requires a new dataset version and an incident record.

**Alternatives:** one shared dataset (leakage), random row splits (near-duplicate leakage), real data
by default (privacy/legal risk), no canary set (cannot detect leakage).

**Consequences:** More dataset curation work. Gate results are credible and reproducible.

**Revisit if:** authorized real-world data becomes available with a documented governance process.

---

### D-032 — Custom deterministic evaluators + Pytest + JSONL; defer DeepEval/Ragas

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Evaluation frameworks add dependencies and can hide metric definitions behind opaque
LLM-judge abstractions. Most ApplySmart metrics (field match, quote support, schema validity, state
transitions, retrieval membership) are deterministic.

**Decision:**

- Use Pytest as the runner/fixture framework.
- Use custom, unit-tested deterministic evaluators for metrics.
- Use version-controlled JSONL datasets with dataset cards.
- Defer DeepEval and Ragas until a documented gap exists; adding one requires a dependency,
  privacy/security review, and a decision record.
- Use Playwright for browser E2E only, never as AI quality evidence.

**Alternatives:** DeepEval now (convenience, dependency/opacity), Ragas now (no vector RAG stack yet),
external eval SaaS (data egress), ad-hoc scripts (not reproducible).

**Consequences:** We own metric code and must test it. Full control, no external data flow.

**Revisit if:** OQ-026 identifies a concrete capability custom evaluators cannot provide.

---

### D-033 — LLM-as-a-Judge limited to semantic qualities

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Some qualities (tone, coherence, helpfulness) are hard to score deterministically. Using
the generating model as its own judge is biased and can be manipulated by candidate text.

**Decision:**

- Judges are allowed only for semantic/subjective qualities.
- Factual accuracy, evidence support, schema validity, security, and privacy are judged
  deterministically.
- The judge model differs from the generator where possible; correlation risk is recorded otherwise.
- Rubrics have explicit anchors and schema-validated JSON output.
- Calibrate against at least 50 human-reviewed examples per rubric; report agreement and Cohen's
  kappa. A proposed gate is kappa ≥0.80; the owner approves the final value.
- Human-review at least 10% of judge decisions in a gate run.
- Judge input is delimited data, the judge has no tools, and injection canaries are asserted absent.

**Alternatives:** no semantic evaluation (blind spot), same-model judge only (bias), human-only review
(not scalable), uncalibrated judge (unreliable gate).

**Consequences:** Judge calibration is ongoing work. Semantic metrics become defensible.

**Revisit if:** calibration fails or a better human-reviewed method emerges.

---

### D-034 — A–E architecture ablation required before adopting complexity

**Status:** Accepted
**Date:** 2026-12-13

**Context:** The README proposes structured extraction, RAG, LangGraph, and verification. Each adds
latency, tokens, failure modes, and infrastructure. Agentic workflows are not inherently more
accurate.

**Decision:** Compare A (single prompt), B (structured prompt), C (structured + retrieval), D
(LangGraph + retrieval), E (LangGraph + retrieval + verification) on identical held-out data with
comparable model settings. Adopt a component only if it improves the primary metric beyond the
confidence interval, introduces no blocking finding, and its cost is justified and within budget.
Otherwise ship the simpler baseline.

**Alternatives:** adopt the full stack by default (unjustified cost), skip ablation (cannot defend
complexity), compare on different data (invalid).

**Consequences:** Some planned complexity may be removed. Architecture decisions become evidence-based.

**Revisit:** whenever a new component is proposed.

---

### D-035 — Real-model evaluation gate; mock cannot substitute

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Mocks make CI fast and deterministic but say nothing about model quality. Silently
replacing a required real-model run with a mock would turn the gate into theater.

**Decision:**

- Fast deterministic evaluations run in CI with the mock provider.
- Required real-model evaluations run separately on pinned model, engine, quantization, and hardware.
- A required real-model run that did not execute is `NOT RUN` and blocks `VERIFIED`.
- Evaluation reports record the full environment and dataset metadata.
- Mock results are labeled as mock results and are never presented as model quality.

**Alternatives:** mock-only gates (meaningless quality signal), live model in CI (slow, flaky,
hardware-bound), no gate (unacceptable).

**Consequences:** AI tasks need GPU access for verification. Release timing depends on hardware.

**Revisit if:** a hosted, privacy-approved evaluation runner becomes available; the substitution
rules remain.

---

### D-037 — Evaluation artifacts are repository-controlled and synthetic by default

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Evaluation datasets and failure examples can contain personal data or reveal prompt
content. Sending them to external services would break the privacy model.

**Decision:**

- Datasets, evaluators, runners, and gate records are version-controlled.
- Reports and raw results live in `reports/benchmarks/`.
- MVP evaluation data is synthetic or anonymized; no real user data.
- No external evaluation SaaS, telemetry, or trace exporter receives evaluation data.
- Failure examples in reports are synthetic and labeled; no real PII.
- Artifact retention follows the repository policy; OQ-030 may extend it.

**Alternatives:** external eval platform (data egress), untracked local results (not reproducible),
real data by default (privacy/legal risk).

**Consequences:** Repository size grows with datasets. Reproducibility and privacy are preserved.

**Revisit if:** OQ-030 or authorized real-data evaluation changes the policy.

---

### D-038 — AI end-to-end evaluation is distinct from browser end-to-end testing

**Status:** Accepted
**Date:** 2026-12-13

**Context:** Playwright can prove the UI works with a mock model, but it cannot prove extraction
accuracy, evidence support, or generation quality. Conflating them creates false confidence.

**Decision:**

- AI E2E evaluations run the complete AI workflow from original raw inputs through verification and
  score the final AI output.
- Browser E2E tests cover UI integration, PDF extraction, progress, accessibility, rendering, vault,
  and session behavior.
- Reports label each type explicitly. Playwright is never cited as AI quality evidence.

**Alternatives:** treat Playwright as AI evaluation (invalid), skip browser E2E (UI regressions),
skip AI E2E (quality blind spot).

**Consequences:** Two suites to maintain; clear, honest evidence.

**Revisit:** never for the separation; tooling may change.

---

### D-039 — Evaluation infrastructure is a Phase 1 foundational milestone

**Status:** Accepted
**Date:** 2026-12-13

**Context:** No implementation has started; only planning documents exist. Evaluation infrastructure
can therefore be introduced before any AI feature without rework.

**Decision:** Place dataset governance, metric adapters, workflow/E2E suites, adversarial suite, judge
calibration, and gate registry immediately after the foundations phase and before tool workflows
(T-013–T-019). Tool tasks (T-030+) depend on the evaluation harness.

**Alternatives:** build tools first and retrofit evaluation (rework, untestable claims), build
evaluation after release (too late).

**Consequences:** Slightly later first user-visible tool; every later task is measurable.

**Revisit if:** the sequencing proves impractical; do not skip the infrastructure.

---

### D-040 — Native host inference bridge for Windows Ollama

**Status:** Accepted (owner, 2026-12-14)
**Date:** 2026-12-14

**Context:** The owner already runs Ollama natively on Windows with managed models. Running a second
Ollama inside Docker would duplicate model storage, waste VRAM/RAM, and diverge from the environment
real-model evaluations must describe. The AI container currently sits only on `internal: true` networks,
so it has no route to the host.

**Decision:**

- Add a dedicated **non-internal** bridge network (for example `host-inference`) used **only** by
  `ai` and, later, `worker`, and only in the native-Ollama override. It is attached together with
  `extra_hosts: host.docker.internal:host-gateway`.
- `redis` and `web` never join that network; Redis keeps no host port and no persistence; `backend`
  and `inference` remain `internal: true` in every mode.
- The inference endpoint is configuration, never prompt-derived. The base URL is validated in settings
  and restricted to an allowlist (`host.docker.internal`, `127.0.0.1`, `localhost`, and the Compose
  service name `inference`), with no userinfo and an http(s) scheme.
- The application still enforces endpoint, timeout, retry, and body limits; no agent or tool gains
  network access, and no tool can choose a URL.
- Native Ollama is expected to listen on the Docker-reachable interface; Windows Firewall must be
  scoped to the Docker/WSL subnet for port 11434. Firewall changes are an owner action, documented, and
  never applied by tooling.
- A loopback-only Ollama variant (host-side port forwarder) is a documented alternative for higher
  isolation, deferred until needed.

**Alternatives:** containerized Ollama (rejected for local development: duplicate models/VRAM), host
networking for the AI container (rejected: too broad), exposing Redis to the host (rejected), running
Ollama on 0.0.0.0 with no firewall rule (rejected).

**Consequences:** The AI container gains outbound reachability to the host (and transitively the local
network) **only in Mode B**, a smaller step than `network_mode: host` but still an isolation reduction
that must be tested and documented. Real-model evaluation reports must record the native host's
hardware, Ollama version, and model digest.

**Revisit if:** a second host, GPU passthrough parity, or stronger egress control (proxy allowlist) is
required.

---

### D-041 - Vault lifecycle UI sequencing independent of the shared tools shell

**Status:** Accepted (Manager sequencing authority, `AGENTS.md` §2)
**Date:** 2026-12-16

**Context:** T-042 (vault lifecycle UI and auto-lock) listed T-028 (shared tool shell: progress,
cancellation, error/retry, session deletion) as a dependency. T-028 depends on T-025, which depends on
T-024, which is blocked by T-010/`OQ-021`. The vault path therefore could not advance while an unrelated
owner decision stayed open, even though nothing in the vault UI needs a job or session surface.

**Decision:** Remove T-028 from T-042's dependencies and activate T-042 `READY`. The vault lifecycle UI:

- is client-only (`IndexedDB` + WebCrypto through `@applysmart/encryption`, Dexie adapter), with no job,
  progress, cancellation, streaming, or session surface;
- lives in an independent `(vault)` route group behind the existing root `AppShell`;
- must not import tools-shell components, job features, `@/server/**`, `next/headers`, or any server-only
  module;
- owns its own accessibility (labelled inputs, `aria-live` lock-state announcements, focus management,
  keyboard operation) and its own browser evidence (real Chromium via Playwright against `next dev` on
  `127.0.0.1:3100`);
- follows `PRIVACY.md` §5 verbatim: 10-minute default idle auto-lock, manual lock, best-effort lock on tab
  close, memory-only keys, no recovery, no server transmission.

**Alternatives:** keep the dependency and stall the vault chain (rejected: no technical benefit,
indefinite delay); decompose T-028 into shell-core and tool-integration (rejected: the shell's value is
job-driven, so it would stay job-blocked and still not unblock the vault UI).

**Consequences:** T-042 ships before the shared shell exists; T-044 (vault integration with tools) owns
reconciling the vault UI with the shell patterns. T-028 keeps its full scope and acceptance criteria for
the tools and stays gated by T-025/T-024/`OQ-021`. No privacy, security, contract, schema, or architecture
rule changes, and no acceptance criterion is weakened.

**Revisit if:** T-042 needs shell chrome or a shared job/error surface, or T-028 lands first and imposes
patterns the vault UI must adopt.

---

## 4. Owner decision record (2026-12-13)

### D-003 — Unified asynchronous job model for all AI tools

**Status:** Accepted (owner, 2026-12-13)

**Context:** Some tools (JD analysis) could finish in a few seconds synchronously. Others (resume
creation) take much longer. Maintaining both synchronous and asynchronous paths doubles error,
cancellation, cleanup, and UI logic.

**Decision:** Every AI tool uses the same job API, even if it completes quickly. `job.create`
returns immediately; the client polls. No long-running synchronous AI request.

**Alternatives:**

1. Synchronous for short tools, async for long ones — lower latency/complexity for short tools, but
   two paths to secure and test.
2. Streaming response — not compatible with validation-before-display and adds proxy complexity.
3. Background tasks inside FastAPI without a queue — loses cancellation/crash recovery.

**Rationale:** One lifecycle, one cleanup path, one ownership model, one UI state machine.

**Consequences:** Even a 5-second JD analysis incurs polling. Job records are created for every
tool. Per-tool latency targets include queue wait.

**Approval needed:** Accept the UX and infrastructure cost of a universal job model.

**Owner decision (2026-12-13):** Approved.

**Revisit if:** short tools demonstrably need synchronous interaction; do not add a second path
without a redesign.

---

### D-004 — Redis Streams + single worker; no Celery/RQ

**Status:** Accepted (owner, 2026-12-13)

**Context:** A queue is needed for long jobs, cancellation, and cleanup. Celery/RQ add a broker
abstraction, result backend, and operational conventions that may be unnecessary at this scale.

**Decision:** Use Redis Streams with a consumer group, one worker process, explicit job hashes, and
TTL cleanup. No Celery, RQ, RabbitMQ, or Kafka.

**Alternatives:** Celery (mature but heavier), RQ (similar), FastAPI BackgroundTasks (no crash
recovery), Postgres queue (adds a database), cloud queue (external dependency/privacy).

**Rationale:** Redis is already required for sessions/rate limits; Streams provide consumer groups,
pending-entry recovery, and acknowledgements without another service.

**Consequences:** We own the worker loop, reclaim, and metrics. Redis memory must be monitored.
No exactly-once delivery; job handlers must be idempotent or side-effect-free.

**Approval needed:** Confirm the operational model and single-worker assumption.

**Owner decision (2026-12-13):** Approved. Requires idempotency, bounded retries, pending-job
recovery, cancellation, queue limits, and complete temporary-data cleanup.

---

### D-005 — In-memory-only LangGraph checkpoints

**Status:** Accepted (owner, 2026-12-13)

**Context:** LangGraph can persist checkpoints to Redis/Postgres. Checkpoints contain resume/JD
plaintext. Durable checkpoints improve crash recovery but create a persistent-data surface and
cleanup obligation.

**Decision:** Use an in-memory checkpointer scoped to the job. Do not persist checkpoints. On worker
crash, the job fails and the user retries from scratch.

**Alternatives:** Redis checkpoints with TTL (faster recovery, more privacy surface), Postgres
(persistent DB, rejected), no checkpoints (current).

**Rationale:** The longest workflow is minutes; resumption is not worth a durable PII store. This
matches NFR-PRIV-001.

**Consequences:** Lost work on crash; no resume-after-restart. Retry is user-visible.

**Approval needed:** Accept the reliability trade-off.

**Owner decision (2026-12-13):** Approved. Worker crashes may require restarting the workflow. Do not
introduce persistent career-data checkpoints.

---

### D-007 — Client-side PDF extraction and generation

**Status:** Accepted (owner, 2026-12-13)

**Context:** PDF.js can extract text in the browser. Server-side parsing/render creates upload,
parser, and SSRF/rendering risk. The referenced PDF service is Puppeteer-based, unlicensed, and
would render user-controlled HTML on the server.

**Decision:**

- Extract PDF text in the browser; send normalized text only.
- Generate the resume PDF in the browser.
- Reject scanned/encrypted PDFs.
- Do not reuse the external PDF service.

**Alternatives:** server-side PyPDF/PDF.js (upload risk), Puppeteer service (SSRF/render risk,
unlicensed), browser print dialog (less deterministic).

**Rationale:** Data minimization, no binary upload, no server rendering surface, simpler deployment.

**Consequences:** Browser compatibility and large-file limits matter. PDF extraction quality varies.
The server cannot help with malformed PDFs.

**Approval needed:** Confirm browser-side processing and the rejection of scanned PDFs.

**Owner decision (2026-12-13):** Approved. Support English text-based PDFs initially; defer OCR and
scanned-PDF support. Evaluate extraction quality, reading order, multi-column resumes, generated PDF
text extraction, and browser compatibility.

---

### D-008 — No embeddings/vector database in the MVP

**Status:** Accepted as modified (owner, 2026-12-13) — see the owner amendment below

**Context:** A single resume/JD produces a small evidence set. Embeddings add a model, vector
storage, latency, and privacy surface. FAISS/pgvector is infrastructure without a proven need.

**Decision:** Structured evidence selection + lexical/BM25 retrieval. No embeddings or vector DB by
default. Add embeddings only after an ablation shows a measurable quality gain on the eval set,
with in-memory, job-scoped storage.

**Alternatives:** FAISS (unnecessary), pgvector (adds Postgres), external embeddings (privacy/cost),
always-embed (complexity).

**Rationale:** Simpler, deterministic, testable, cheaper, and privacy-positive.

**Consequences:** Semantic matching may be weaker for synonym-heavy text; the alias map and LLM
fallback handle some cases. Revisit with evidence.

**Approval needed:** Accept the quality/complexity trade-off.

**Owner amendment (2026-12-13):** Approved with modifications.

- Do not introduce a permanent vector database.
- Implement structured evidence selection and BM25 as the initial retrieval baseline.
- Do not exclude semantic embeddings from the MVP.
- Plan an ablation: A exact structured retrieval, B BM25, C semantic embedding, D hybrid
  lexical + semantic, E hybrid retrieval with reranking (only if justified).
- Evaluate retrieval recall and precision, end-to-end accuracy, latency, token consumption, memory
  usage, and inference cost.
- Adopt semantic retrieval only if measured improvements justify its complexity.
- Use job-scoped in-memory vector storage when required.

---

### D-009 — Provider abstraction; Ollama dev; vLLM candidate; benchmark gate

**Status:** Accepted as modified (owner, 2026-12-13) — see the owner amendment below

**Context:** Ollama is easy for development. vLLM offers continuous batching and structured-output
features but is heavier. The target GPU and concurrency are unknown.

**Decision:**

- Implement a provider interface with mock, Ollama, and vLLM/OpenAI-compatible adapters.
- Development default: Ollama.- Production candidate: whichever passes T-017 on target hardware.
- Pin model, quantization, and engine versions.
- No external LLM APIs.

**Alternatives:** Ollama only (simpler, may not meet throughput), vLLM only (harder dev), hosted
API (violates self-hosted requirement).

**Rationale:** Avoid locking the architecture before measurement; keep a deterministic mock for CI.

**Consequences:** Two adapters to maintain; benchmark work before launch. Model behavior may differ
by engine.

**Approval needed:** Confirm the benchmark gate and the hardware budget (OQ-001/OQ-002).

**Owner amendment (2026-12-13):** Approved with modifications.

- The provider abstraction is approved.
- Initially implement only the deterministic mock provider and the Ollama provider.
- Defer the vLLM implementation until benchmark results or production throughput requirements
  justify it.
- Benchmark candidates, not final selections: Qwen3 8B, Qwen2.5 7B, Qwen2.5 3B; embedding candidates
  BGE-small and nomic-embed-text; independent judge candidate Gemma 3 12B, subject to hardware
  availability and calibration.
- Start with one primary runtime model. Do not introduce multiple runtime models without measurable
  justification.

**Owner amendment (2026-12-14) — native Windows Ollama:** The owner runs Ollama natively on the Windows
development host and manages models there. Therefore:

- Local development and real-model evaluation use the **native Windows Ollama** through
  `http://host.docker.internal:11434`; the AI service and evaluation runner stay containerized.
- Do **not** start a second Ollama instance in Compose and do **not** download duplicate models.
- The deterministic **mock provider remains the default** for tests, CI, and onboarding.
- A containerized `inference` service (Ollama or a benchmark-selected engine) remains an **optional
  future deployment** configuration, not a local-development requirement.
- vLLM stays deferred until benchmarks justify it.
- Model selection remains benchmark-driven; no model is pinned by this amendment.

---

### D-010 — Vault key-wrapping + per-record HKDF + AES-256-GCM

**Status:** Accepted (architecture; owner, 2026-12-13) — parameters/library validated at implementation

**Context:** The vault must encrypt records without a server and support passphrase changes. Simple
"derive one key from passphrase and encrypt every record" makes passphrase changes expensive and
increases nonce-reuse blast radius.

**Decision:**

- Argon2id derives a KEK.
- A random 32-byte vault key is wrapped by the KEK.
- Per-record keys are derived from the vault key via HKDF with record ID/type.
- AES-256-GCM with random 96-bit nonce and AAD.
- Passphrase change re-wraps the vault key.
- No recovery key by default.

**Alternatives:** one key for all records (simpler, worse), PBKDF2 (native but weaker), server-side
KMS (breaks no-server model), per-record passphrase (unusable).

**Rationale:** Standard composition, efficient passphrase change, domain separation, authenticated
encryption.

**Consequences:** More crypto code to test; Argon2 WASM dependency; no recovery. Must use an audited
library, never custom crypto.

**Approval needed:** Approve parameters, library, and no-recovery policy (OQ-005/OQ-019).

**Owner decision (2026-12-13):** Architectural design approved. Requires audited cryptographic
libraries, secure nonce handling, authenticated metadata, versioned encryption formats, and
independent security review. Exact KDF parameters and library selection require implementation-time
validation. No passphrase recovery in the MVP.

---

### D-017 — Retention defaults

**Status:** Accepted (development defaults; owner, 2026-12-13) — production legal review pending

**Context:** The README sets a 30-minute maximum retention target after workflow completion. Session
TTL is not specified. Legal review is pending.

**Decision:**

- Raw input deleted at terminal state.
- Result and metadata: 30 minutes after terminal.
- Session: 12 hours idle, 24 hours absolute.
- Rate counters: ≤1 hour.
- Logs: 7 days; metrics: 30 days (aggregated).
- All configurable; hard caps enforced.

**Alternatives:** shorter (better privacy, worse UX), longer (worse privacy), no session TTL
(unacceptable).

**Rationale:** Meets the README target and keeps a usable session for a job-search session.

**Consequences:** Users may lose results if they wait; the UI must warn and offer re-run/export.

**Approval needed:** Legal/privacy review and owner sign-off (OQ-006).

**Owner decision (2026-12-13):** Development defaults approved: raw input deleted at terminal state;
results retained at most 30 minutes; session idle TTL 12 hours; session absolute TTL 24 hours; rate
counters at most 1 hour; content-free logs 7 days; aggregated metrics 30 days. Cleanup must cover
queued, running, failed, cancelled, expired, and completed jobs. Production privacy and legal review
remains pending.

---

### D-023 — Git initialization and hosting

**Status:** Accepted design (owner, 2026-12-13) — owner configures the remote and commits

**Context:** A local Git repository now exists (initialized on 2026-12-13) but has no commits and no
remote. Implementation without versioned review is unsafe; the planning rules prohibit the Manager
from committing.

**Decision:** The owner should make an initial commit, choose a private remote, and confirm hosting
before implementation starts. The Coder must not run `git init`, commit, or push unless explicitly
authorized.

**Alternatives:** proceed without commits (rejected; no review history), let the Coder initialize or
commit (violates separation), use a different VCS (no requirement).

**Consequences:** T-001 can create files without commits, but review/diff evidence is weaker until the
planning package is committed. The owner must decide before implementation.

**Approval needed:** Owner action.

**Owner decision (2026-12-13):** Use a private GitHub repository. The owner configures the remote and
creates commits. Do not initialize, commit, push, or modify Git configuration without explicit
authorization.

---

### D-027 — Production hosting jurisdiction and provider

**Status:** Deferred (owner, 2026-12-13)

**Context:** Hosted inference means the operator processes plaintext. Jurisdiction, residency, and
provider access affect the privacy notice and legal posture.

**Decision:** Deferred to the owner. The architecture supports a self-hosted single host or a GPU
rental. The choice must be recorded before production.

**Alternatives:** self-hosted on owned hardware, dedicated GPU rental, cloud VM with GPU.

**Consequences:** Deployment hardening and privacy notices depend on the answer.

**Approval needed:** Owner/legal.

**Owner decision (2026-12-13):** Deferred. Production hosting provider, jurisdiction, and GPU budget
will be decided after local benchmarking. Do not block unrelated development tasks. Production
release remains blocked until these decisions are resolved.

---

### D-029 — Project license

**Status:** Proposed (owner recommends Apache-2.0, 2026-12-13) — subject to confirmation

**Context:** The README says "to be decided." External inspiration/reuse and model licenses also
matter.

**Decision:** Deferred. Do not copy external code until the project license and the source license
are compatible. Verify model licenses (Qwen3, embedding model) before distribution.

**Alternatives:** MIT, Apache-2.0, AGPL-3.0, proprietary.

**Consequences:** Public release and contributions are blocked until decided.

**Approval needed:** Owner/legal.

**Owner proposal (2026-12-13):** Apache-2.0 is recommended as the project license, subject to owner
confirmation and dependency/model license review. Do not assume external repository code can be
reused.

---

### D-036 — Threshold and baseline registry with change control

**Status:** Accepted design (owner, 2026-12-13) — numeric thresholds still need approval (OQ-028)

**Context:** `EVALS.md` proposes initial thresholds and regression tolerances. Without an approved
registry, a task could pass by choosing a convenient number, and a failing implementation could
"fix" the gate by weakening it.

**Decision:**

- Maintain a version-controlled gate registry containing dataset IDs/versions/hashes, metric names,
  thresholds, regression tolerances, baseline IDs, and approval records.
- A baseline is identified by dataset + split + model + engine + quantization + prompt/schema +
  hardware.
- Threshold changes require a written decision, justification, new baseline, and full held-out re-run.
- Expected outputs and thresholds are never modified in the same change that is being evaluated.
- Until the owner approves the numeric values, the `EVALS.md` §7 values are proposals, not gates.

**Alternatives:** thresholds in code comments (undiscoverable), no registry (silent drift), per-task
ad-hoc thresholds (inconsistent), no change control (gaming).

**Consequences:** Extra governance step per AI task. Gate results are comparable over time.

**Approval needed:** Approve the initial thresholds and regression tolerances (OQ-028), and the
change-control process.

**Owner decision (2026-12-13):** Registry design approved. It separates (1) strict security and
privacy gates, (2) AI quality targets calibrated against measured baselines, and (3) hardware-dependent
performance and cost budgets. Initial accuracy percentages remain engineering targets until
validated. Threshold changes require documented justification and owner approval. Never weaken
thresholds or modify expected outputs to pass a failing implementation.

**Revisit if:** the metric set or baseline methodology changes.

---

## 5. Deferred and rejected options

| Option | Status | Reason |
|---|---|---|
| PostgreSQL + Prisma | Rejected for MVP | Persistent-data surface; no accounts/history requirement. |
| NextAuth | Rejected for MVP | No accounts. |
| Server-side encrypted career database | Deferred | Key management, breach risk, contradicts minimization. |
| FAISS/pgvector | Deferred | No proven retrieval need. |
| Celery/RQ/RabbitMQ | Deferred | Redis Streams sufficient. |
| Kubernetes | Deferred | Single host; no HA requirement. |
| SSE/WebSocket progress | Deferred | Polling sufficient. |
| Server-side PDF rendering | Rejected for MVP | Upload/render/SSRF risk; unlicensed external service. |
| Durable LangGraph checkpoints | Deferred | PII persistence; crash recovery not worth it yet. |
| External LLM APIs | Rejected | Violates self-hosted/privacy goals. |
| External analytics/APM | Rejected | Data leakage. |
| OCR | Deferred | Scope/latency. |
| Public REST API | Deferred | No confirmed requirement. |
| Gmail/GitHub integrations | Deferred | Phase 2; high-risk. |
| Recovery key | Deferred | Key-management trade-off. |
| DeepEval / Ragas | Deferred | Custom deterministic evaluators first (D-032); revisit on a documented gap. |
| External evaluation SaaS / telemetry | Rejected | Evaluation data must not leave the host (NFR-EVAL-012). |
| Same-model self-judging for factual quality | Rejected | Bias; factual tasks use deterministic/human ground truth (D-033). |
| Mock-only quality gates | Rejected | No model-quality evidence; real-model runs are mandatory (D-035). |

---

## 6. Outstanding owner decisions

The owner decided the 2026-12-13 packet. Remaining items:

1. **D-029** — project license: Apache-2.0 recommended; needs owner confirmation and dependency/model
   license review. (release)
2. **D-027** — production jurisdiction/provider and GPU budget: deferred until after local
   benchmarking. (T-050, release)
3. **D-020** — Phase 2 OAuth design. (T-053+)
4. **Numeric thresholds and regression tolerances** under D-036 (OQ-028). (T-013F, all AI gates)
5. **Judge model, evaluation hardware, annotation capacity** (OQ-023/OQ-024/OQ-025). (T-013E, T-017)
6. **Target hardware/model artifacts** (OQ-001/OQ-003/OQ-020). (T-017, T-050)

The owner may approve, modify, or reject each in writing. Until then, the plan is a draft, not an
authorization to build.

---

## 7. Open questions

| ID | Question | Owner | Needed by |
|---|---|---|---|
| OQ-001 | Target GPU/hardware and monthly budget? | Owner | T-017 |
| OQ-002 | Ollama or vLLM for production? | Owner + AI lead | T-017 |
| OQ-003 | Which model/quantization passes the benchmark? | AI lead | T-017+ |
| OQ-004 | Approve unified async job + Redis Streams? | Owner | T-024 |
| OQ-005 | Approve vault KDF parameters, library, no recovery? | Owner/security | T-040 |
| OQ-006 | Approve retention/session TTLs and legal basis? | Owner/legal | T-008/T-011 |
| OQ-007 | Is Gmail `readonly` acceptable for Phase 2? | Owner/legal | T-053 |
| OQ-008 | Can any external repo be reused, and under what license? | Owner/legal | T-053+ |
| OQ-009 | Is a public third-party API required? | Owner | T-050 |
| OQ-010 | Is OCR/scanned PDF required for launch? | Owner | T-020 |
| OQ-011 | Browser/accessibility contract? | Owner | T-039 |
| OQ-012 | Hosting jurisdiction/residency? | Owner/legal | T-050 |
| OQ-013 | Git hosting and CI provider? | Owner | T-001/T-006 |
| OQ-014 | Project license? | Owner | Release |
| OQ-015 | Self-hosted monitoring requirement? | Owner/operator | T-012/T-050 |
| OQ-016 | Are embeddings/RAG required? | Owner/AI lead | T-032 |
| OQ-017 | Non-English support in first release? | Owner | T-030+ |
| OQ-018 | SLA/support requirement? | Owner | T-050 |
| OQ-019 | Recovery key for vault? | Owner/security | T-040 |
| OQ-020 | Approved model artifacts/quantizations? | Owner/AI lead | T-017/T-050 |
| OQ-021 | Are hashed IP buckets acceptable? | Owner/legal | T-010 |
| OQ-022 | Log/metric retention periods? | Owner/operator | T-012 |
| OQ-023 | Which separate open-weight judge model and budget? | Owner/AI lead | T-013E |
| OQ-024 | Evaluation hardware and real-model gate frequency? | Owner | T-017/T-048 |
| OQ-025 | Human annotation capacity for gold labels and judge calibration? | Owner | T-013/T-013E |
| OQ-026 | Is DeepEval/Ragas needed, or custom evaluators only? | AI lead | T-015 |
| OQ-027 | Source/authorization for non-synthetic evaluation data? | Owner/legal | T-013 |
| OQ-028 | Approve EVALS.md thresholds and regression tolerances? | Owner | All AI gates |
| OQ-029 | When are Phase 2/3 evaluation suites required? | Owner | T-053+ |
| OQ-030 | Retention and access rules for evaluation artifacts? | Owner/security | T-015/T-047 |

---

## 8. Assumptions recorded

See `SPEC.md` §7 for the full list. The decisions above rely on:

- Single-host, low-concurrency MVP.
- English text-based PDFs; no OCR.
- Modern browsers with WebCrypto/WASM/IndexedDB.
- Trusted operator/host.
- Open-weight model licenses permit self-hosting.
- No legal requirement for account-based deletion in the MVP.
- The 30-minute result retention target is acceptable.
- No passphrase recovery is acceptable.
- No external LLM APIs.

If any assumption fails, the affected decisions must be reopened. Do not quietly code around a
failed assumption.

---

## 9. Change process

1. Propose a decision with context, alternatives, rationale, and consequences.
2. Record it here with a status.
3. The owner approves or rejects proposed high-impact decisions in writing.
4. Update dependent tasks in `NOTES.md`.
5. Update `SPEC.md`, `ARCHITECTURE.md`, `PRIVACY.md`, and `THREAT_MODEL.md` if affected.
6. Add tests that enforce the decision.
7. Never edit a decision's history; supersede it with a new ADR.
