# SPEC.md — ApplySmart Functional and Non-Functional Requirements

**Status:** DRAFT — awaiting owner approval (owner decisions OQ-021, local hardware/evaluation, Apache-2.0 in principle recorded 2026-12-16)
**Version:** 0.2.0
**Date:** 2026-12-16
**Owner:** Manager
**Implementation target:** MVP = README Phase 1 (core tools, vault, PDF export) plus the privacy,
security, evaluation, and operational foundations required to run it.

---

## 1. Document conventions

Every item is labeled:

| Label | Meaning |
|---|---|
| **CONFIRMED** | Stated in `README.md` or explicitly required by the repository owner. Binding. |
| **ASSUMPTION** | A planning assumption needed to proceed. Must be validated or replaced before it becomes binding. |
| **RECOMMENDATION** | Architect's proposed approach. Not binding until accepted in `DECISIONS.md`. |
| **OPEN** | Unresolved. Has an owner and a blocking task or decision. |

Priority:

| Priority | Meaning |
|---|---|
| **MUST** | MVP cannot ship without it. |
| **SHOULD** | Required unless explicitly deferred by the Manager. |
| **COULD** | Valuable, but safe to defer. |
| **PH2** | Phase 2/3 only. Not in MVP. |

No performance or accuracy number in this document is a measured result. Numbers copied from the
README are **targets/hypotheses** and require a benchmark report before being presented as achieved.

---

## 2. Product scope

### 2.1 MVP included

- Resume Analyzer
- JD Analyzer
- Gap Finder
- JD Questionnaire
- Resume Creator
- Cover Letter Generator
- Optional encrypted Personal Vault in the browser
- Client-side PDF export
- Anonymous sessions, ephemeral job execution, automatic cleanup
- Evaluation and benchmark infrastructure
- Local Docker Compose deployment with a deterministic mock inference profile

### 2.2 MVP excluded

- Accounts, login, passwords, email verification, password reset
- Server-side user profiles or career database
- Email Assistant and Gmail integration
- Application Tracker and email-based status tracking
- GitHub analyzer
- Conversational career assistant, workflow builder, interview preparation
- OCR for scanned documents
- Non-English UI and documents
- Public third-party API
- Mobile-native applications
- Payments, subscriptions, team workspaces, admin console
- Kubernetes, cloud-managed databases, persistent vector databases
- External commercial LLM APIs
- Server-side OAuth token storage
- Durable LangGraph checkpoints across worker restarts
- Server-side HTML-to-PDF rendering

### 2.3 Product principles (confirmed)

1. No mandatory registration or login.
2. Every tool works independently.
3. Persistent personal data storage is optional.
4. Generated claims must be supported by evidence.
5. Deterministic code is preferred over LLM calls.
6. Agentic workflows must be bounded, observable, and testable.
7. External actions require user authorization.
8. Privacy, accuracy, and efficiency take priority over unnecessary complexity.
9. Every AI capability is evaluation-driven: it has versioned datasets, explicit metrics, a baseline,
   and a gate before it is considered complete. Unmeasured improvements are never claimed.

---

## 3. Actors and journeys

| Actor | Description |
|---|---|
| Anonymous user | A person using one or more tools without an account. |
| Returning anonymous user | A user who still has a valid session cookie or a browser vault. |
| Operator | Person deploying and maintaining the instance. |
| Attacker | Any unauthenticated network client, malicious document author, or compromised dependency. |

### Primary journeys

1. **Quick analysis:** paste/upload a resume and a job description → review structured analysis and
   evidence → optionally save to vault.
2. **Gap review:** analyze resume + JD → see matched, partial, missing requirements and learning
   suggestions.
3. **Questionnaire:** paste application questions → receive evidence-backed draft answers → edit and
   copy.
4. **Tailored resume:** select evidence → generate tailored resume → review claim ledger → export
   PDF.
5. **Cover letter:** generate from verified evidence → edit → export.
6. **Vault:** create passphrase-protected vault → save profile/answers/resumes → lock/unlock → export
   encrypted backup → delete records or entire vault.
7. **Session deletion:** delete the anonymous session and all server-side temporary data immediately.

---

## 4. Functional requirements

### 4.1 Anonymous session

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-SES-001 | No MVP tool may require an account, login, email address, or personal identifier. | MUST | CONFIRMED | E2E: every tool usable with only a session cookie. |
| FR-SES-002 | The server creates an opaque, high-entropy anonymous session ID and sets it in an HttpOnly, Secure (production), SameSite=Lax cookie. The cookie contains no personal data. | MUST | CONFIRMED | Cookie attribute tests; entropy review. |
| FR-SES-003 | Every job, result, cancellation, and deletion request must be checked against the session that owns the resource. A valid job ID alone is insufficient. | MUST | CONFIRMED | Cross-session IDOR tests. |
| FR-SES-004 | The user can delete the session and all server-side temporary data from the UI. Deletion invalidates the cookie and all associated jobs/results. | MUST | CONFIRMED | Deletion E2E; post-deletion access returns not found. |
| FR-SES-005 | Sessions expire after a documented idle period and an absolute maximum. Expired sessions are unrecoverable. | MUST | RECOMMENDATION | Time-travel/Redis TTL tests. |
| FR-SES-006 | A new session is created only through an explicit server-issued flow; session IDs are never accepted from query parameters, request bodies, or client-generated values. | MUST | RECOMMENDATION | Forged-cookie and fixation tests. |

### 4.2 Job execution

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-JOB-001 | All AI operations execute as asynchronous jobs with a stable job ID, not inside a long-lived HTTP request. | MUST | CONFIRMED | API contract; timeout tests. |
| FR-JOB-002 | A job has explicit states: `queued`, `running`, `succeeded`, `failed`, `cancelled`, `expired`. Invalid transitions are rejected. | MUST | RECOMMENDATION | State-machine unit tests. |
| FR-JOB-003 | The client can observe coarse progress (phase and percentage or step count) without exposing chain-of-thought or raw prompts. | MUST | RECOMMENDATION | API contract; UI tests. |
| FR-JOB-004 | The user can request cancellation. Queued jobs cancel immediately; running jobs stop at the next safe node boundary. Cancellation is best-effort and always ends in a terminal state. | MUST | CONFIRMED | Cancellation tests at each phase. |
| FR-JOB-005 | Job submission accepts an idempotency key and returns the existing job for a repeated request with the same key and session. | SHOULD | RECOMMENDATION | Duplicate submission tests. |
| FR-JOB-006 | Failures return a typed, user-safe error code and message. Internal details, prompts, stack traces, and hostnames are never returned. | MUST | CONFIRMED | Error-taxonomy tests. |
| FR-JOB-007 | Raw job input is deleted when the job reaches a terminal state. Results expire no later than 30 minutes after terminal state by default. | MUST | CONFIRMED | TTL/cleanup tests. |
| FR-JOB-008 | Per-session and global concurrency/quotas are enforced. Exhausted quotas return a clear retry/queue response, not a generic failure. | MUST | RECOMMENDATION | Rate-limit and queue-depth tests. |
| FR-JOB-009 | Every successful result includes a schema version, warnings, evidence references, and a claim ledger where applicable. | MUST | CONFIRMED | Contract tests. |
| FR-JOB-010 | Retries are bounded, counted, and observable. There is no unbounded reflection, retry loop, or silent re-execution. | MUST | CONFIRMED | Retry-limit tests; metrics. |

### 4.3 Document intake

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-INGEST-001 | The user can paste text or upload a text-based PDF. In the MVP, PDF text extraction happens in the browser; the binary file is not uploaded to ApplySmart servers. | MUST | RECOMMENDATION | Browser extraction tests; network inspection. |
| FR-INGEST-002 | Input limits are enforced: file size, page count, character count, and question count. Scanned, encrypted, or unsupported PDFs receive a clear, actionable error. | MUST | CONFIRMED | Boundary and malformed-PDF tests. |
| FR-INGEST-003 | Input text is normalized and sanitized (control characters, null bytes, excessive whitespace) while preserving line breaks and source locators needed for evidence. | MUST | RECOMMENDATION | Normalization fixtures. |
| FR-INGEST-004 | Uploaded and pasted content is treated as untrusted data. It cannot change system instructions, select tools, request network access, or authorize actions. | MUST | CONFIRMED | Prompt-injection corpus. |

### 4.4 Evidence and claims

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-EVID-001 | Professional information is represented as structured evidence items with stable IDs, source type, source locator, and text excerpt. | MUST | CONFIRMED | Schema/contract tests. |
| FR-EVID-002 | Every generated professional claim references one or more evidence items or is explicitly marked unknown. | MUST | CONFIRMED | Claim-ledger tests. |
| FR-EVID-003 | Deterministic validators verify that referenced evidence exists and that quoted support is present in the source after normalization. | MUST | CONFIRMED | Validator tests with fabricated quotes. |
| FR-EVID-004 | Unsupported claims are removed or flagged with a user-visible warning. They are never silently retained. | MUST | CONFIRMED | Unsupported-claim eval; zero-tolerance gate on the eval set. |
| FR-EVID-005 | User-confirmed information may create a new evidence item marked `user_confirmed`; it is never presented as document-extracted. | SHOULD | RECOMMENDATION | Provenance tests. |

### 4.5 Resume Analyzer

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-RESUME-001 | Extract a structured profile: contact fields, summary, work experience, education, skills, projects, and certifications. | MUST | CONFIRMED | Field-level precision/recall eval. |
| FR-RESUME-002 | Preserve employer names, titles, dates, degrees, and certifications exactly as written. Do not infer missing dates or normalize facts beyond a documented mapping. | MUST | CONFIRMED | Exact-match tests on gold data. |
| FR-RESUME-003 | Attach evidence references to every extracted field or item. | MUST | CONFIRMED | Evidence coverage tests. |
| FR-RESUME-004 | Flag ambiguous, conflicting, or missing fields instead of guessing. | MUST | CONFIRMED | Ambiguity fixtures. |
| FR-RESUME-005 | Unknown values remain `null` or absent; the system does not invent them. | MUST | CONFIRMED | Negative fixtures. |

### 4.6 JD Analyzer

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-JD-001 | Extract role title, company (if present), mandatory requirements, optional requirements, responsibilities, and qualifications. | MUST | CONFIRMED | Extraction eval. |
| FR-JD-002 | Distinguish mandatory from optional requirements and preserve source quotes for each. | MUST | CONFIRMED | Gold-label comparison. |
| FR-JD-003 | Normalize skills through a deterministic, versioned alias map. Do not invent requirements not present in the text. | MUST | RECOMMENDATION | Alias-map unit tests; negative fixtures. |
| FR-JD-004 | Flag ambiguous or contradictory requirements with the source text. | SHOULD | RECOMMENDATION | Ambiguity fixtures. |

### 4.7 Gap Finder

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-GAP-001 | Compare resume evidence against job requirements and classify each as matched, partial, missing, or unknown. | MUST | CONFIRMED | Classification eval. |
| FR-GAP-002 | Use deterministic matching first (exact/alias/skill graph) and the LLM only for genuinely ambiguous semantic comparisons. | MUST | RECOMMENDATION | Call-count and ablation tests. |
| FR-GAP-003 | Every match, partial match, and gap cites resume evidence and the JD quote it relates to. | MUST | CONFIRMED | Citation validator tests. |
| FR-GAP-004 | Never mark a requirement matched without evidence. Any score is labeled as an aid, not an objective truth. | MUST | CONFIRMED | Adversarial evidence tests. |
| FR-GAP-005 | Explain missing evidence and suggest learning areas without claiming the user lacks a skill that is merely undocumented. | SHOULD | CONFIRMED | Wording/review tests. |

### 4.8 JD Questionnaire

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-QST-001 | Answer application questions using verified evidence and previously saved answers. | MUST | CONFIRMED | Answer eval. |
| FR-QST-002 | Retrieve exact stored answers and evidence before generating. Show the source(s) used. | MUST | CONFIRMED | Retrieval tests. |
| FR-QST-003 | If the answer is unknown, request user input or mark it unknown. Do not invent experience, motivation, salary, availability, or personal details. | MUST | CONFIRMED | Unknown-answer fixtures. |
| FR-QST-004 | Respect question-specific length and format constraints (word/character limits, yes/no, dates). | MUST | RECOMMENDATION | Constraint tests. |
| FR-QST-005 | The user can edit and approve each answer before copying or saving it. | MUST | CONFIRMED | UI E2E. |

### 4.9 Resume Creator

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-GEN-001 | Generate a tailored resume from verified evidence and a target job description. | MUST | CONFIRMED | Generation eval. |
| FR-GEN-002 | Use a bounded planner → generator → verifier flow: select evidence, draft, verify claims, optionally repair once. | MUST | RECOMMENDATION | Graph tests; call-count limits. |
| FR-GEN-003 | Introduce no new facts. Every bullet and summary sentence is traceable to evidence. | MUST | CONFIRMED | Zero unsupported claims on eval set. |
| FR-GEN-004 | Preserve factual fields (employers, titles, dates, degrees) verbatim from evidence. | MUST | CONFIRMED | Exact-field comparison. |
| FR-GEN-005 | Produce a structured resume object and a renderable view suitable for client-side PDF export. | MUST | CONFIRMED | Schema and render tests. |
| FR-GEN-006 | The deterministic verifier rejects unsupported claims; repair is capped and failure is explicit. | MUST | CONFIRMED | Failure-path tests. |
| FR-GEN-007 | The user can review the evidence behind each claim and compare generated text with source evidence before export. | MUST | CONFIRMED | UI E2E. |

### 4.10 Cover Letter

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-COVER-001 | Generate a cover letter from verified evidence and the target job description. | MUST | CONFIRMED | Generation eval. |
| FR-COVER-002 | Do not introduce unsupported claims, employers, metrics, or motivation. | MUST | CONFIRMED | Unsupported-claim eval. |
| FR-COVER-003 | Provide length and tone controls; the user can edit the result. | SHOULD | CONFIRMED | UI tests. |
| FR-COVER-004 | Export as text and, where supported, PDF. | SHOULD | CONFIRMED | Export tests. |

### 4.11 Personal Vault

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-VAULT-001 | The vault is optional and requires no ApplySmart account. Tools work fully without it. | MUST | CONFIRMED | E2E without vault. |
| FR-VAULT-002 | The vault is encrypted in the browser with Argon2id-derived key material and AES-256-GCM authenticated encryption. | MUST | CONFIRMED | Crypto unit tests and test vectors. |
| FR-VAULT-003 | The vault locks automatically after a configurable idle period and can be locked manually. Key material is memory-only. | MUST | CONFIRMED | Auto-lock tests. |
| FR-VAULT-004 | The vault can store profile data, original/generated resumes, saved answers, job descriptions, application history, and preferences. | MUST | CONFIRMED | Record-type tests. |
| FR-VAULT-005 | The user can delete individual records and the entire vault. Deletion is confirmed and irreversible. | MUST | CONFIRMED | Deletion tests. |
| FR-VAULT-006 | The user can export and import an encrypted, versioned vault bundle. | MUST | CONFIRMED | Round-trip tests. |
| FR-VAULT-007 | Passphrase changes re-wrap the vault key; records do not need to be re-encrypted. | SHOULD | RECOMMENDATION | Re-wrap tests. |
| FR-VAULT-008 | The UI clearly warns that a forgotten passphrase cannot be recovered and that browser storage can be evicted. | MUST | CONFIRMED | Copy review; E2E. |
| FR-VAULT-009 | The passphrase, derived keys, and vault plaintext are never transmitted to, logged by, or stored on ApplySmart servers. | MUST | CONFIRMED | Network and storage inspection. |
| FR-VAULT-010 | Vault use is opt-in. No tool may require the vault or silently write to it. | MUST | CONFIRMED | E2E and code review. |

### 4.12 PDF

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-PDF-001 | Generate a downloadable PDF resume from the structured resume object in the browser. | MUST | CONFIRMED | Visual and text-layer tests. |
| FR-PDF-002 | The PDF must contain selectable text, a logical reading order, embedded/standard fonts, and no rasterized text. | MUST | CONFIRMED | Text extraction test; ATS smoke test. |
| FR-PDF-003 | The MVP does not send untrusted HTML or resume content to a server-side HTML-to-PDF renderer. | MUST | RECOMMENDATION | Architecture review; network inspection. |

### 4.13 Phase 2/3 (deferred, not MVP)

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| FR-PH2-001 | Gmail authorization uses OAuth Authorization Code + PKCE with minimal scopes. Email sending requires explicit, payload-bound user approval. Refresh tokens are not persisted server-side in the MVP. | PH2 | CONFIRMED | Separate design and security review. |
| FR-PH2-002 | Application tracking stores status and history in the encrypted vault or another user-controlled store. | PH2 | CONFIRMED | Deferred. |
| FR-PH2-003 | GitHub analysis uses a bounded, allowlisted tool-calling agent with SSRF and rate-limit protections. | PH2 | CONFIRMED | Deferred. |
| FR-PH2-004 | The conversational career assistant uses reusable, bounded subgraphs with human approval for external actions. | PH2 | CONFIRMED | Deferred. |

---

## 5. Non-functional requirements

### 5.1 Privacy

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-PRIV-001 | No centralized user profile database. No persistent server-side career data, resumes, generated results, or embeddings. | MUST | CONFIRMED | Storage inventory; Redis key audit. |
| NFR-PRIV-002 | The hosted AI service may process plaintext professional information temporarily. The product must not claim zero-knowledge processing. | MUST | CONFIRMED | Copy review; privacy tests. |
| NFR-PRIV-003 | Remove unnecessary personal identifiers before inference wherever practical, without destroying the professional content needed for the task. | MUST | CONFIRMED | Redaction tests; before/after fixtures. |
| NFR-PRIV-004 | Temporary retrieval indexes and embeddings, if used, are session/job-scoped and destroyed at job cleanup. | MUST | CONFIRMED | Cleanup tests. |
| NFR-PRIV-005 | Default retention: raw input deleted at terminal job state; results ≤30 minutes after terminal; session ≤12 hours idle and ≤24 hours absolute. Configurable by the operator. | MUST | RECOMMENDATION | TTL tests; configuration tests. |
| NFR-PRIV-006 | Automatic cleanup runs for successful, failed, cancelled, and expired jobs, including queued and interrupted work. | MUST | CONFIRMED | Lifecycle test matrix. |
| NFR-PRIV-007 | Deletion accounts for queue entries, checkpoints, temporary files, logs, failed jobs, and derived indexes. | MUST | CONFIRMED | Deletion audit. |
| NFR-PRIV-008 | No request/response payload logging, no external telemetry, no analytics, no third-party tracing. Metadata logs are redacted and minimized. | MUST | CONFIRMED | Log inspection; dependency audit. |
| NFR-PRIV-009 | OAuth access/refresh tokens are never persisted on the server in the MVP. | MUST | CONFIRMED | Architecture review. |
| NFR-PRIV-010 | The privacy notice explains server-side plaintext processing, retention, vault limitations, and the absence of passphrase recovery. | MUST | CONFIRMED | Copy review. |
| NFR-PRIV-011 | The product does not request special-category data and warns users not to upload it. | SHOULD | RECOMMENDATION | Copy review. |
| NFR-PRIV-012 | Backups, snapshots, and crash dumps must not contain ephemeral user data. Redis persistence is disabled. | MUST | CONFIRMED | Deployment inspection. |

### 5.2 Security

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-SEC-001 | Production traffic uses TLS 1.2+ (prefer 1.3), HSTS, and secure cookies. | MUST | CONFIRMED | Deployment test. |
| NFR-SEC-002 | Session cookies are HttpOnly, Secure, SameSite=Lax, path-scoped; mutations require same-origin/CSRF checks. | MUST | CONFIRMED | Cookie/CSRF tests. |
| NFR-SEC-003 | Every resource access enforces session ownership. Cross-session access returns a non-enumerating not-found response. | MUST | CONFIRMED | IDOR test matrix. |
| NFR-SEC-004 | Per-session, per-IP-bucket, and global rate/concurrency limits protect the GPU and queue. | MUST | RECOMMENDATION | Load/abuse tests. |
| NFR-SEC-005 | AI, worker, Redis, inference, and metrics are not publicly exposed. Only the edge proxy publishes ports. | MUST | CONFIRMED | Port scan; Compose review. |
| NFR-SEC-006 | Web→AI calls are authenticated with a service secret, timestamp, nonce, and body signature; replay is rejected. | MUST | RECOMMENDATION | Signature/replay tests. |
| NFR-SEC-007 | Redis requires authentication, has no persistence, has memory limits, and stores only TTL-bound ephemeral data. | MUST | RECOMMENDATION | Compose and runtime tests. |
| NFR-SEC-008 | All external input is validated with Zod/Pydantic and bounded by size, count, depth, and time. | MUST | CONFIRMED | Fuzz/boundary tests. |
| NFR-SEC-009 | Prompt injection cannot escalate tools, change system instructions, trigger network access, or authorize actions. Uploaded content is data only. | MUST | CONFIRMED | Injection corpus; tool-authorization tests. |
| NFR-SEC-010 | No arbitrary shell, filesystem, browser, or HTTP tools. Phase 2 egress uses an allowlist with SSRF and redirect protections. | MUST | CONFIRMED | Tool inventory; SSRF tests. |
| NFR-SEC-011 | External side effects require human approval bound to the exact payload and a one-time token. | MUST | CONFIRMED | Approval/replay tests (Phase 2). |
| NFR-SEC-012 | Dependencies, lockfiles, container images, and model artifacts are pinned and scanned in CI. | MUST | CONFIRMED | CI security gate. |
| NFR-SEC-013 | The web app uses a strict CSP, Trusted Types where supported, no third-party scripts, and safe rendering of model output. | MUST | RECOMMENDATION | CSP tests; XSS corpus. |
| NFR-SEC-014 | Secrets are supplied via environment/secret files, never committed, logged, or baked into images. | MUST | CONFIRMED | Secret scan. |
| NFR-SEC-015 | Security headers are set; errors are sanitized; debug endpoints are disabled in production. | MUST | CONFIRMED | Header/error tests. |
| NFR-SEC-016 | Model weights and inference images are obtained from pinned, verified sources. | SHOULD | RECOMMENDATION | Supply-chain checklist. |

**Approved rate-limiting controls (OQ-021 resolved by D-042, owner 2026-12-16):** per-IP buckets use
HMAC-SHA-256 with a CSPRNG-generated master of at least 32 random bytes and per-UTC-day derived
subkeys; raw IPs are never persisted, logged, or returned. Forwarding headers are ignored unless
trusted-proxy mode is enabled and the request arrived through verified ingress (bound and validate the
chain before selecting its configured hop; other headers ignored; unverified/malformed/missing →
shared unknown bucket). IPv4/IPv4-mapped/IPv6-/64 canonicalization handles shared NAT and IPv6 rotation; session and
IP limits are enforced atomically all-or-none; counters are short-lived Redis keys with TTLs ending at
the window (short windows ≤1 h; daily quotas ≤24 h aligned to UTC day); rejections return HTTP 429 /
tRPC `TOO_MANY_REQUESTS` with a safe `retryAfterSeconds`/`Retry-After`; no permanent tracking; the
limiter fails closed on storage outage. Detailed design: `DECISIONS.md` D-042, `PRIVACY.md` §6.6,
`THREAT_MODEL.md` TM-021/TM-049–TM-052.

### 5.3 Performance and cost (targets are unmeasured hypotheses)

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-PERF-001 | Per-tool input/output token budgets are enforced before and during calls. Exceeding a budget fails clearly rather than silently truncating critical data. | MUST | RECOMMENDATION | Budget tests; metrics. |
| NFR-PERF-002 | Per-call, per-node, and per-job timeouts; maximum steps, LLM calls, and retries are enforced. | MUST | CONFIRMED | Limit tests. |
| NFR-PERF-003 | P50/P95 latency is measured on named hardware, model, quantization, prompt version, and concurrency. No latency claim without a report. | MUST | CONFIRMED | Benchmark report. |
| NFR-PERF-004 | Concurrency is capped to protect GPU memory and latency. Queue wait is visible to the user. | MUST | RECOMMENDATION | Load tests. |
| NFR-PERF-005 | Cold-start and warm-model behavior are documented separately. | SHOULD | RECOMMENDATION | Benchmark. |
| NFR-PERF-006 | Accuracy is defined per feature with precision/recall/F1, exact match, citation support, or task-specific metrics. README percentages are targets, not results. | MUST | CONFIRMED | Eval report. |

Initial hypotheses from the README (not guarantees):

| Feature | Accuracy target | Token budget | Latency target |
|---|---:|---:|---:|
| Resume Analyzer | 95–98% | 2–4K | 10–25s |
| JD Analyzer | 93–97% | 1.5–3K | 5–15s |
| JD Questionnaire | 90–96% | 2–5K | 10–30s |
| Gap Finder | 90–95% | 3–6K | 15–35s |
| Resume Creator | 90–95% | 6–12K | 30–75s |
| Cover Letter | 92–97% | 2–4K | 10–25s |
| Email Assistant | 95–98% | 1–2K | 5–15s (Phase 2) |
| GitHub Analyzer | 85–95% | 8–20K | 30–120s (Phase 2) |
| Full workflow | 90–95% | 12–22K | 60–150s |

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-COST-001 | Token, call, latency, retry, and queue metrics are recorded per job without payloads. Cost per operation is computed from measured GPU throughput and a documented hourly cost assumption. | MUST | RECOMMENDATION | Metrics tests; cost report. |
| NFR-COST-002 | Model and engine selection is based on a reproducible benchmark, not popularity. | MUST | CONFIRMED | Decision gate T-017. |
| NFR-COST-003 | Embeddings/vector databases are not introduced unless evaluation shows a measurable benefit over structured/lexical retrieval. | SHOULD | RECOMMENDATION | Ablation report. |

### 5.4 Reliability

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-REL-001 | If inference is unavailable, jobs fail with a clear retryable error; the web app remains usable. | MUST | RECOMMENDATION | Fault-injection tests. |
| NFR-REL-002 | Job submission is idempotent per session and idempotency key. | SHOULD | RECOMMENDATION | Duplicate tests. |
| NFR-REL-003 | A worker crash does not leave a permanently `running` job; it becomes failed/expired and is cleaned up. | MUST | RECOMMENDATION | Crash/reclaim tests. |
| NFR-REL-004 | Retries do not duplicate side effects or corrupt results. | MUST | CONFIRMED | Retry tests. |
| NFR-REL-005 | Web, AI, and inference expose health and readiness endpoints; the edge does not route to unready services. | MUST | RECOMMENDATION | Health tests. |

### 5.5 Observability

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-OBS-001 | Structured logs include request ID, job ID (opaque), tool, phase, duration, and error code. They never include input text, outputs, prompts, cookies, tokens, or PII. | MUST | CONFIRMED | Log-redaction tests. |
| NFR-OBS-002 | Metrics cover latency, token counts, LLM calls, retries, queue depth, failures, cancellations, and cleanup lag. | SHOULD | RECOMMENDATION | Metrics tests. |
| NFR-OBS-003 | No external APM, tracing, or telemetry in the MVP. Metrics stay on the host. | MUST | CONFIRMED | Dependency/network audit. |
| NFR-OBS-004 | Admin/debug access is absent or separately authenticated and audited. No prompt inspection endpoint in production. | MUST | RECOMMENDATION | Route inventory. |

### 5.6 Accessibility and compatibility

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-A11Y-001 | Core flows meet WCAG 2.2 AA: labels, contrast, focus, keyboard operation, error identification. | SHOULD | RECOMMENDATION | Automated + manual audit. |
| NFR-A11Y-002 | Progress, errors, and completion are announced to assistive technology without stealing focus. | SHOULD | RECOMMENDATION | Screen-reader checks. |
| NFR-A11Y-003 | Reduced-motion preferences are respected; no essential information is conveyed by color alone. | SHOULD | RECOMMENDATION | UI review. |
| NFR-COMP-001 | Supported browsers: current Chromium, Firefox, and Safari with WebCrypto, WASM, and IndexedDB. Unsupported browsers receive a clear notice. | SHOULD | ASSUMPTION | Browser matrix. |
| NFR-COMP-002 | MVP is English-only and supports text-based PDFs only. No OCR. | MUST | ASSUMPTION | Scope tests; copy. |
| NFR-COMP-003 | Layout is responsive and usable on desktop and tablet; mobile supports text tools with reduced PDF fidelity. | SHOULD | RECOMMENDATION | Responsive tests. |

### 5.7 Development and operations

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-DEV-001 | `docker compose` with the mock inference profile starts the full stack locally without a GPU. | MUST | RECOMMENDATION | Clean-machine smoke test. |
| NFR-DEV-002 | Windows PowerShell is a first-class development environment. Python tests run in the container. | MUST | CONFIRMED | Runbook; CI. |
| NFR-DEV-003 | Builds are reproducible: pinned tool versions, lockfiles, pinned images, no floating `latest`. | MUST | CONFIRMED | CI; lockfile review. |
| NFR-DEV-004 | CI runs lint, typecheck, unit, contract, structure, and security checks without a GPU or network model. | MUST | RECOMMENDATION | CI pipeline. |
| NFR-DEV-005 | Every behavior change updates the relevant docs, contracts, and task report. | MUST | CONFIRMED | Review checklist. |

### 5.8 Evaluation (Evaluation-Driven Development)

Evaluation is an architectural requirement, not a post-implementation QA activity. The authoritative
methodology, datasets, metrics, and thresholds are in `EVALS.md`. Requirements here are binding.

| ID | Requirement | Priority | Label | Verification |
|---|---|---|---|---|
| NFR-EVAL-001 | Every AI component has a versioned dataset, deterministic evaluators, a recorded baseline, explicit acceptance thresholds, and a regression tolerance **before** implementation begins. | MUST | CONFIRMED | Task readiness check; EVALS.md gate registry. |
| NFR-EVAL-002 | The seven evaluation layers are mandatory where applicable: component, workflow, end-to-end AI, regression, adversarial/security, performance/cost, and ablation. | MUST | CONFIRMED | Per-task evaluation gate matrix. |
| NFR-EVAL-003 | Development, held-out, adversarial, canary, and regression splits are separate. Prompt or threshold tuning on held-out data invalidates the gate and requires re-versioning. | MUST | CONFIRMED | Split hash and access audit; no-tuning rule. |
| NFR-EVAL-004 | Deterministic evaluators are used wherever code can decide. LLM-as-a-Judge is allowed only for semantic/subjective qualities, calibrated against human-reviewed examples, and never as the sole evaluator of the same model's output. | MUST | CONFIRMED | Judge calibration report; evaluator unit tests. |
| NFR-EVAL-005 | Fast deterministic evaluations run in CI without a GPU or network. Real-model evaluations run separately on pinned model, engine, quantization, and hardware. | MUST | CONFIRMED | CI logs; real-model run metadata. |
| NFR-EVAL-006 | A required real-model evaluation cannot be replaced by a mock. If it cannot run, the task is `BLOCKED`/`NOT RUN`, never `VERIFIED`. | MUST | CONFIRMED | Review evidence. |
| NFR-EVAL-007 | Every evaluation report records model, version, quantization, engine, prompt/schema version, dataset version and split hashes, inference settings, hardware, date, sample size, and uncertainty. | MUST | CONFIRMED | Report schema check. |
| NFR-EVAL-008 | Metrics include precision/recall/F1, exact match, Retrieval Recall@K, evidence-supported and unsupported claim rates, verifier false-positive/false-negative rates, structured-output validity, workflow completion, tool-selection accuracy, retry frequency, tokens, model calls, P50/P95/P99 latency, GPU/memory, cost per operation, and end-to-end task success. | MUST | CONFIRMED | Metric definitions and tests. |
| NFR-EVAL-009 | Architecture strategies A–E (single prompt, structured prompt, structured+RAG, LangGraph+RAG, LangGraph+RAG+verification) are compared on identical held-out data and comparable model settings. An added component is adopted only if it produces a measurable benefit that justifies its latency, token, and infrastructure cost. | MUST | CONFIRMED | Ablation report; decision record. |
| NFR-EVAL-010 | Expected results, datasets, and thresholds are not modified to make an implementation pass. Threshold changes require documented Manager approval, justification, and a new baseline. | MUST | CONFIRMED | Change log; review finding if violated. |
| NFR-EVAL-011 | Security/privacy violations, unauthorized actions, and accepted fabricated professional claims are blocking findings regardless of other metric improvements. | MUST | CONFIRMED | Blocking-finding list. |
| NFR-EVAL-012 | Evaluation data is synthetic, anonymized, or explicitly authorized. It is never sent to an unauthorized external model, telemetry service, or evaluation SaaS. | MUST | CONFIRMED | Dataset cards; network audit. |
| NFR-EVAL-013 | AI end-to-end evaluation uses original user inputs and scores final AI quality. It is distinct from browser-level Playwright tests, which never substitute for AI quality evidence. | MUST | CONFIRMED | Suite separation; report labels. |
| NFR-EVAL-014 | Evaluation artifacts (datasets, evaluators, runners, gate registry) are version-controlled; results are stored in `reports/benchmarks/` with the command used. | MUST | CONFIRMED | Repository inspection. |
| NFR-EVAL-015 | No accuracy, latency, token, or cost improvement is claimed without a reproducible report in `reports/benchmarks/`. | MUST | CONFIRMED | Report cross-check. |

Initial thresholds are **proposals** in `EVALS.md` §7 and require owner approval (OQ-028) before they
gate a task. Until approved, they are planning targets, not measured results.

---

## 6. Acceptance gates

### MVP release gates

1. Every MUST requirement is implemented or explicitly waived by the owner in `DECISIONS.md`.
2. Zero cross-session data exposure in the security test suite.
3. Zero unsupported or fabricated professional claims accepted on held-out and adversarial datasets.
4. Zero unauthorized external actions (no external actions in MVP).
5. Structured-output validity meets the approved threshold on held-out data, including after the
   single bounded repair, with zero invalid outputs accepted.
6. Required retention and deletion tests pass for success, failure, cancellation, expiry, and worker
   crash.
7. No secrets, real personal data, external telemetry, or payload logging in the repository or
   runtime.
8. Public ports limited to the edge proxy; AI, worker, Redis, and inference are unreachable from the
   host network except through approved development bindings.
9. Mandatory component, workflow, end-to-end AI, adversarial/security, and regression evaluations
   pass on held-out data against an approved baseline.
10. The A–E architecture ablation report exists and the shipped architecture is justified by
    measured benefit, not assumption.
11. Real-model evaluation evidence exists for every AI-related MUST capability. Mock-only evidence
    is not accepted.
12. Performance/accuracy/cost reports record hardware, model, engine, quantization, prompt, dataset,
    settings, sample size, and uncertainty. Any target not met is stated plainly.
13. Independent review completed; no open P0/P1 findings and no unapproved threshold changes.

### Definition of done (product)

A user can complete each MVP journey without an account, understand what is stored and for how long,
delete their session, optionally use an encrypted vault, and export an evidence-backed resume—while
the operator can deploy, monitor, and clean up the system without a persistent user database.

---

## 7. Assumptions

| ID | Assumption | Impact if false |
|---|---|---|
| A-001 | Single-host deployment with low concurrency (1–2 jobs at a time) for the MVP. | Queue, Redis, and concurrency design need revision. |
| A-002 | Inputs are text-based PDFs or pasted text, in English. | OCR/multilingual work moves into scope. |
| A-003 | Users have modern browsers with WebCrypto, WASM, and IndexedDB. | Vault/browser PDF extraction need fallbacks. |
| A-004 | The operator is trusted and controls the host; the threat model protects users from other users and network attackers, not from a malicious host operator. | Hosted-inference privacy guarantees change materially. |
| A-005 | No legal requirement mandates account-based deletion or verifiable parental consent for the MVP. | Legal review and product changes required. |
| A-006 | Open-weight model licenses permit self-hosting and commercial use. | Model choice must change. |
| A-007 | An 8B-class quantized model fits the target GPU with acceptable latency. | Model/hardware plan must change. |
| A-008 | A 30-minute post-completion retention window is acceptable to users and the owner. | Retention, UX, and cleanup change. |
| A-009 | Users accept that a lost vault passphrase is unrecoverable. | Recovery-key design required. |
| A-010 | No external LLM APIs are used in the MVP. | Privacy and cost model change. |
| A-011 | Synthetic/anonymized evaluation data is sufficient to make initial decisions. | Real-data governance required before benchmarking. |
| A-012 | Target hardware is available for real-model evaluation runs, separate from CI. **Resolved for initial evaluations (owner 2026-12-16):** the owner's existing Windows PC (RTX 3060 12 GB, 16 GB RAM) with native Ollama is used; production hardware remains deferred (D-043/D-027). | Production quality gates need production hardware later. |
| A-013 | Human reviewers are available to certify gold labels and judge calibration sets. **Direction (owner 2026-12-16):** start with a manageable human-reviewed calibration dataset and propose an expansion plan based on observed errors and statistical uncertainty (D-044). | Gold-label/judge calibration remains constrained by actual human capacity. |
| A-014 | A separate, licensed open-weight judge model can run on the same host for semantic judging. **Open (OQ-023):** judge model is selected through calibration/benchmarking, preferring a different family; no candidate is installed/approved yet (D-044). | LLM-judge metrics cannot be calibrated or used until a candidate is available. |

**Owner decisions 2026-12-16 (D-042–D-045):** OQ-021 approved with privacy-preserving HMAC rate
limiting; initial development/evaluation uses the owner's Windows PC and native Ollama (Qwen3 8B is an
initial benchmark candidate only if available/compatible—currently not installed; no auto-download;
initial candidate is not the final model); real-model baselines are established before final numeric
thresholds are requested; judge model selection is by calibration/benchmarking (prefer different
family); Apache-2.0 approved in principle subject to dependency/reused-code license compatibility
checks; production hosting/GPU rental/jurisdiction deferred until local benchmarks; priority is the
first complete real-model vertical slice; planning documents/task statuses/review consolidation are
exclusively Manager-owned (`AGENTS.md`).

---

## 8. Open questions

| ID | Question | Owner | Blocks |
|---|---|---|---|
| OQ-001 | What production GPU/hardware and hosting environment will be used, and what is the monthly budget? **Deferred (owner 2026-12-16):** initial development/evaluation uses the owner's existing PC + native Ollama; production hosting/GPU rental/jurisdiction deferred until local benchmarks (D-043, D-027). | Owner | T-050 (production) |
| OQ-002 | Is Ollama or vLLM the production inference engine? **Partially resolved (D-009):** native Ollama for initial development/evaluation; vLLM deferred; production engine deferred until local benchmarks. | Owner + AI lead | T-050 (production) |
| OQ-003 | Which model and quantization pass the benchmark? **Candidates (D-009/D-043):** Qwen3 8B is an initial benchmark candidate only if available/compatible (not installed locally), qwen2.5:7b is an installed local candidate; the initial candidate is not the final production model; final choice is benchmark-driven. | AI lead | T-017+ |
| OQ-004 | Is the unified async job/Redis Streams architecture approved? **Resolved:** D-003/D-004 accepted. | Owner | – |
| OQ-005 | Are the proposed vault KDF parameters and no-recovery policy approved? **Resolved:** D-010 accepted; T-040/T-041 verified. | Owner + security reviewer | – |
| OQ-006 | Are the default session/retention periods acceptable for the target jurisdiction? **Partially resolved:** D-017 development defaults accepted; legal basis/jurisdiction review deferred with D-027. | Owner/legal | T-050/legal |
| OQ-007 | Is Gmail `readonly` scope acceptable for Phase 2 tracking, or should tracking be manual? | Owner/legal | T-053 |
| OQ-008 | Can any external repository be reused, and under what license? | Owner/legal | T-053+ |
| OQ-009 | Is a public third-party API required? | Owner | T-014? (contracts), T-050 |
| OQ-010 | Is OCR/scanned-PDF support required for launch? | Owner | T-020 |
| OQ-011 | Which browsers and accessibility level are contractual? | Owner | T-039 |
| OQ-012 | Which jurisdiction hosts production data, and what residency rules apply? | Owner/legal | T-050 |
| OQ-013 | Where will the Git repository and CI run? **Resolved (owner 2026-12-16):** private GitHub repository; owner configures the remote; no automatic push or credentials (D-023). T-006A waits for the owner remote. | Owner | T-006A (owner configures remote) |
| OQ-014 | What license will ApplySmart use? **Resolved in principle (owner 2026-12-16):** Apache-2.0, subject to dependency and reused-code license compatibility checks (D-029). | Owner | Release checks |
| OQ-015 | Is self-hosted metrics/monitoring required, or are logs sufficient? | Owner/operator | T-012, T-050 |
| OQ-016 | Does the owner want embeddings/RAG beyond structured+lexical retrieval? **Resolved (D-008, modified):** no permanent vector DB; run an A–E retrieval ablation and adopt semantic retrieval only if justified. | Owner/AI lead | T-032 |
| OQ-017 | Is non-English support required in the first release? | Owner | T-030+ |
| OQ-018 | Is an SLA/support commitment required? | Owner | T-050 |
| OQ-019 | Should the vault support a recovery key? | Owner/security | T-040 |
| OQ-020 | Which exact model artifacts/quantizations are approved for distribution? **Open, benchmark-driven:** record model digest/quantization in T-017; initial candidates are not final; owner approves final artifacts before release (D-043). | Owner/AI lead | T-017 (report)/T-050 |
| OQ-021 | Are hashed IP buckets acceptable? **Resolved (owner 2026-12-16):** privacy-preserving HMAC-SHA-256 IP rate limiting approved (D-042); no raw IP persistence/logging; daily key derivation; trusted-proxy validation; short-lived counters. | Owner/legal | – |
| OQ-022 | Log and metric retention periods? | Owner/operator | T-012 |
| OQ-023 | Which separate open-weight judge model and token budget are approved? **Open:** select through calibration and benchmarking; prefer a different model family; no specific judge model approved/installed yet (D-044). | Owner/AI lead | T-013E |
| OQ-024 | What evaluation hardware is available, and how often must real-model gates run? **Resolved for initial evaluations (owner 2026-12-16):** owner's existing Windows PC + native Ollama (RTX 3060 12 GB; D-043); run frequency/baselines follow D-044. | Owner | T-017/T-048 |
| OQ-025 | What human annotation capacity exists for gold labels and judge calibration? **Direction (owner 2026-12-16):** start with a manageable human-reviewed calibration dataset and propose an expansion plan based on observed errors and statistical uncertainty (D-044). | Owner | T-013/T-013E |
| OQ-026 | Is an evaluation framework (DeepEval/Ragas) needed, or are custom evaluators sufficient? **Resolved:** D-032 custom-first; defer frameworks. | AI lead | – |
| OQ-027 | What is the source and authorization for any non-synthetic evaluation data? **Resolved for initial work:** synthetic/sanitized/versioned artifacts only (D-037/D-044); real data needs separate authorization. | Owner/legal | – |
| OQ-028 | Are the proposed EVALS.md §7 thresholds and regression tolerances approved? **Open/deferred:** establish real-model baselines first; then Manager requests owner approval of final numeric thresholds (D-044). Proposed thresholds remain unapproved. | Owner | All AI gates |
| OQ-029 | When are Phase 2/3 evaluation suites required? **Deferred:** Phase 2/3 not authorized (T-053–T-057). | Owner | T-053+ |
| OQ-030 | What are the retention and access rules for evaluation artifacts? **Initial:** synthetic/sanitized/versioned, repository-controlled, no external evaluator/telemetry (D-037/D-044); formal retention/access approval remains. | Owner/security | T-015/T-047 |

---

## 9. Traceability

The task board in `NOTES.md` maps each task to requirement IDs. The evaluation gates for each
AI-related task are mapped in `NOTES.md` and specified in `EVALS.md`. The review checklist in
`REVIEW.md` requires the reviewer to confirm that every task requirement is covered by evidence,
including the required evaluation layers. A requirement without a task is a planning defect; a task
without a requirement is scope creep; an AI task without an evaluation gate is not `READY`.
