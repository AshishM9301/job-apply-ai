# PRIVACY.md — ApplySmart Privacy and Data Lifecycle

**Status:** DRAFT — awaiting owner and legal review
**Version:** 0.1.0
**Date:** 2026-12-13
**Owner:** Manager
**Related:** `SPEC.md` (NFR-PRIV-*), `ARCHITECTURE.md`, `THREAT_MODEL.md`, `DECISIONS.md`

---

## 1. Purpose and honesty statement

ApplySmart is designed around data minimization, anonymous use, and optional client-side encryption.
It is **not** a zero-knowledge system.

In the default deployment, self-hosted open-weight models run on a server controlled by the
operator. Resumes, job descriptions, and generated text are processed in plaintext in server memory
while a job runs. The inference server may also hold plaintext in its context/KV cache and GPU
memory. The browser vault is encrypted end-to-end in the browser, but only data that the user chooses
to put in the vault is protected that way.

The product must never claim:

- "We cannot see your data."
- "Everything is end-to-end encrypted."
- "Your resume never leaves your device."
- "We store nothing" without the retention caveats.
- "The AI is private" without explaining hosted inference.

What the product can claim, if the implementation and tests hold:

- No account is required.
- Career data is not persistently stored on the server.
- Temporary server data is deleted on a bounded schedule.
- The optional vault is encrypted in the browser before storage.
- The user can delete the session and its temporary data.
- No external analytics, advertising, or commercial LLM APIs are used in the MVP.

---

## 2. Data inventory

| Data class | Examples | Where processed | Where stored | Retention |
|---|---|---|---|---|
| Anonymous session identifier | Random opaque ID, signed cookie | Web server | Browser cookie; Redis session record | 12h idle, 24h absolute (proposed) |
| Session binding | HMAC of session ID | Web, AI | Redis job records | Job lifetime |
| Resume/JD text | Pasted text or extracted PDF text | Browser, web, AI, inference | Web request memory; Redis job input; worker memory; inference memory | Deleted at job terminal state |
| Structured career data | Profile, experience, skills | AI, worker | Redis job result | ≤30 min after terminal |
| Evidence ledger | Quotes and locators | AI, worker | Redis result | ≤30 min after terminal |
| Generated resume/cover letter | Text and claim ledger | AI, worker, browser | Redis result; optionally vault | ≤30 min server; user-controlled in vault |
| Saved answers | Questionnaire answers | Browser vault; passed per job | Encrypted IndexedDB; Redis during job | User-controlled; job TTL |
| Vault passphrase | User secret | Browser only | Never stored | Memory only |
| Vault keys | KEK, vault key, record keys | Browser only | Memory only | Until lock/close |
| Vault records | Profile, resumes, answers, JDs, history | Browser only | Encrypted IndexedDB; encrypted export file | User-controlled |
| Rate-limit metadata | Coarse counters, hashed IP bucket | Web Redis | Redis | Window, ≤1h |
| Replay nonce | Random value | AI Redis | Redis | 60s |
| Operational logs | Request/job IDs, tool, timing, error code | Web, AI, worker | Local stdout/files | 7 days proposed |
| Metrics | Counts, latency, tokens, errors | Web, AI, worker | Local metrics store | 30 days proposed, aggregated |
| OAuth tokens (Phase 2) | Access/refresh token | Browser/vault; server memory per request if approved | Not persisted server-side in MVP | Per request/session |
| Model weights | Not user data | Inference host | Local disk | Operator-managed |

### Data explicitly not collected in the MVP

- Name, email, phone, address, or account profile (unless the user types it into a resume/JD)
- Passwords or government identifiers
- Payment information
- Precise geolocation
- Advertising identifiers
- Cross-site tracking identifiers
- Special-category data (health, ethnicity, religion, sexual orientation, etc.)
- Biometrics
- Contacts or address book
- Browsing history

Users are warned not to upload special-category or unnecessary sensitive data.

---

## 3. Processing purposes and legal posture

| Purpose | Data | Basis/assumption |
|---|---|---|
| Provide the requested analysis/generation | Resume/JD text, answers | User-initiated processing; legitimate service delivery |
| Maintain an anonymous session | Random session ID | Necessary for tool operation and ownership |
| Protect the service | Rate counters, hashed IP bucket, job metadata | Security/abuse prevention |
| Evaluate quality offline | Synthetic/anonymized fixtures | No real user data |
| Operate the service | Redacted logs/metrics | Reliability and security |

**OPEN:** Legal review is required for the target jurisdiction(s), lawful basis, privacy notice,
cookie rules, international transfers, and whether anonymous session identifiers or hashed IPs are
personal data under applicable law. No legal compliance claim is made by this document.

---

## 4. Data flows

### 4.1 Resume/JD analysis

```text
Browser
  ├─ PDF text extraction (local)
  ├─ normalized text + locators
  ▼
Next.js (validate, session check, no body logging)
  ▼
FastAPI internal API (job record, input in Redis with TTL)
  ▼
Worker (in-memory job state)
  ▼
Inference (plaintext prompt, no prompt logging)
  ▼
Worker (schema + evidence validation)
  ▼
Redis result (TTL 30 min)
  ▼
Browser (display; optional encrypted vault save)
```

Plaintext exists temporarily in server memory, Redis, and inference memory. It is not written to a
server database, object store, or durable checkpoint.

### 4.2 Personal Vault

```text
Passphrase → Argon2id (WASM, Web Worker) → KEK
Random vault key → wrapped by KEK → vault header
Vault key → HKDF per record → AES-256-GCM → IndexedDB
```

- The passphrase, KEK, vault key, record keys, and plaintext never leave the browser.
- The server never receives vault ciphertext unless the user explicitly exports/imports a file, and
  even then the file is handled locally.
- The server cannot recover a lost passphrase.
- XSS or a malicious browser extension can access the vault while it is unlocked. This is a
  residual risk, not eliminated by encryption.

### 4.3 Session deletion

```text
User clicks Delete session
  → web verifies cookie + CSRF
  → web revokes session and deletes web keys
  → web calls AI purge(binding)
  → AI cancels jobs and deletes job/input/result/idempotency keys
  → web clears cookie
```

If the AI purge fails, the UI reports a partial deletion and offers retry. Redis TTL is the
backstop. The system must not show "deleted" while server-side job data is still readable.

---

## 5. Encryption design (Personal Vault)

### 5.1 Cryptographic primitives

| Purpose | Primitive | Notes |
|---|---|---|
| Passphrase KDF | Argon2id | Via an audited WASM implementation (e.g., `argon2-browser` or an approved equivalent) in a Web Worker |
| Key wrapping | AES-256-GCM | Wraps a random 32-byte vault key |
| Record encryption | AES-256-GCM | 256-bit key, 96-bit random nonce |
| Per-record key derivation | HKDF-SHA-256 | IKM = vault key; salt = record ID; info = format/type |
| Randomness | `crypto.getRandomValues` | 16-byte salts, 32-byte keys, 12-byte nonces |
| Storage | IndexedDB (Dexie.js) | Ciphertext only |

No custom cryptographic algorithm is implemented. The application composes established primitives
through WebCrypto and an audited Argon2 WASM library. If no acceptable Argon2 library is available,
the fallback must be a separate decision; do not silently substitute PBKDF2.

### 5.2 Proposed parameters

These are proposals pending benchmark on target low-end devices:

```text
Argon2id:
  memory: 64 MiB
  iterations: 3
  parallelism: 1
  salt: 16 random bytes
  output: 32 bytes
  target derivation time: 500–1000 ms on the reference device
```

Minimum acceptable: OWASP-style Argon2id settings (at least 19 MiB, 2 iterations, 1 lane), stored
per vault so parameters can evolve. Parameters are recorded in the vault header; the client refuses
unreasonably weak parameters on import.

### 5.3 Vault format (v1)

Header (unencrypted, integrity-bound when used as AAD):

```json
{
  "formatVersion": 1,
  "kdf": {
    "algorithm": "argon2id",
    "salt": "base64url",
    "memoryKiB": 65536,
    "iterations": 3,
    "parallelism": 1,
    "hashLength": 32
  },
  "wrappedKey": {
    "nonce": "base64url",
    "ciphertext": "base64url"
  },
  "createdAt": "ISO-8601",
  "label": "optional user label, encrypted separately if sensitive"
}
```

Record:

```json
{
  "id": "uuid-v4",
  "type": "profile | resume | answer | job_description | application | preference",
  "version": 1,
  "nonce": "base64url",
  "ciphertext": "base64url",
  "createdAt": "ISO-8601",
  "updatedAt": "ISO-8601"
}
```

Rules:

- KEK = Argon2id(passphrase, salt, params).
- Vault key = 32 random bytes, wrapped with AES-256-GCM using KEK.
- Wrapped-key AAD = canonical header fields (format version, KDF params, salt, creation time).
- Record key = HKDF-SHA-256(vaultKey, salt = UTF-8(record ID), info = `applysmart/record/v1/<type>`).
- Record AAD = UTF-8(`<formatVersion>|<type>|<id>`).
- Nonce = 12 random bytes, unique per encryption. Per-record key derivation limits nonce-reuse
  impact; the client still generates a fresh nonce for every write.
- Passphrase change: derive a new KEK from a new salt, re-wrap the same vault key, update the header.
  Records are unchanged.
- Export: a JSON bundle containing the header and ciphertext records, plus a format version and
  integrity checksum. Import validates structure, version, KDF bounds, and record AAD before merge
  or replace.
- Lock: drop references to keys and plaintext; zero `Uint8Array` buffers where possible. JavaScript
  cannot guarantee memory zeroization due to GC copies; this is documented as best-effort.
- Auto-lock: default 10 minutes idle, plus manual lock and lock on tab close where the browser
  allows. Sensitive operations require an unlocked vault.

### 5.4 What encryption does and does not protect

Protects against:

- Another local user reading IndexedDB at rest.
- A stolen laptop/disk image without the passphrase.
- A server-side breach of a synced/exported vault file.
- Casual browser storage inspection.

Does not protect against:

- XSS while the vault is unlocked.
- A malicious browser extension or compromised browser.
- A keylogger or malware on the device.
- A weak passphrase guessed offline.
- Loss of the passphrase (no recovery).
- Browser eviction or profile deletion (data loss).
- A malicious site with the same origin (must be prevented by CSP and deployment hygiene).

---

## 6. Server-side storage and retention

### 6.1 Principles

1. No persistent career database.
2. Every ephemeral key has a TTL.
3. Raw input is deleted at terminal state, even before the result TTL.
4. No Redis persistence, snapshots, or mounted volume.
5. No server backups of ephemeral data.
6. Cleanup is defense in depth: immediate transition cleanup + TTL + sweeper.

### 6.2 Retention schedule

| Item | Default | Configurable | Hard maximum |
|---|---|---|---|
| Session | 12h idle / 24h absolute | Yes | 24h absolute |
| Raw job input | Deleted at terminal | Yes | 30 min from creation |
| Job result | 30 min after terminal | Yes | 30 min |
| Job metadata | 30 min after terminal | Yes | 30 min |
| Idempotency key | 10 min | Yes | 10 min |
| Replay nonce | 60 s | Yes | 5 min |
| Rate counter | Window-based | Yes | 1 h |
| LangGraph checkpoint | Job lifetime (memory) | No | Job lifetime |
| Retrieval index | Job lifetime (memory) | No | Job lifetime |
| Metadata logs | 7 days proposed | Yes | 30 days |
| Aggregated metrics | 30 days proposed | Yes | 90 days |
| Vault | User-controlled | N/A | N/A |
| Encrypted export | User-controlled | N/A | N/A |

### 6.3 Cleanup triggers

- Job reaches `succeeded`, `failed`, `cancelled`, or `expired`.
- Session deletion.
- TTL expiry on every Redis key.
- Periodic sweeper for orphaned keys, stale indexes, and dead stream entries.
- Worker startup reclaim of stale pending messages.
- Deployment shutdown/restart: Redis has no persistence, so data is lost; document that in-flight
  jobs fail.

### 6.4 Logs, metrics, and telemetry

Allowed in logs:

- Timestamp, level, service, request ID, job ID (opaque), tool name, phase, duration, status, error
  code, queue depth, token counts, model identifier.

Forbidden in logs:

- Resume/JD text, generated text, prompts, model messages, evidence text, answers, names, emails,
  phone numbers, cookies, session IDs, session bindings, tokens, passphrases, vault data, raw IPs,
  user agents, full URLs with query strings.

Controls:

- Structured logging with an allowlist of fields.
- Redaction tests.
- No external telemetry, APM, tracing, crash reporting, or analytics.
- Logs are local to the host; the operator controls access and rotation.
- Request bodies are never logged, including on errors.
- Debug mode must not enable payload logging in production.

### 6.5 Evaluation and benchmark artifacts

Evaluation is a separate data domain with its own handling rules:

- MVP evaluation datasets are synthetic, anonymized, or explicitly authorized. No production user
  data is copied into a dataset.
- Datasets and dataset cards live under `services/ai/evals/datasets` and are version-controlled.
  Reports and raw results live under `reports/benchmarks`.
- Failure examples in reports are synthetic and labeled; they never include real names, emails,
  employers, or other PII.
- Evaluation runs use the local inference service. No external evaluation SaaS, telemetry, or trace
  exporter receives dataset content or model output.
- LLM judges receive delimited candidate text as data, have no tools, and are injection-tested.
- Artifact access is operator-only; the web app and public API never expose evaluation data.
- Artifact retention follows the repository policy. Removing or replacing a dataset requires a new
  version and a recorded reason.
- Evaluation datasets and expected results are test assets: they are not edited to match an
  implementation, and held-out data is not used for tuning.

Threats: TM-043–TM-047. Requirements: NFR-EVAL-003/004/012, D-031/D-033/D-037.

---

## 7. Deletion guarantees

### 7.1 User-initiated session deletion

Must delete:

- Session record and cookie.
- All job metadata, inputs, results, and idempotency keys for the session binding.
- Session job index.
- Any job-scoped retrieval index/checkpoint in worker memory (job cancellation + process-local
  cleanup).
- References in logs? Logs contain only opaque IDs; they are not joined to content and expire on
  schedule. The deletion documentation must be precise: logs may retain an opaque job ID and timing
  metadata, but no content.

Must not claim:

- Immediate deletion from GPU memory or backups that do not exist.
- Deletion from a user's browser vault (separate action).
- Deletion from a third-party service (none in MVP).

Failure handling:

- If AI purge fails, return `partial` and offer retry.
- If Redis is unavailable, return an error and do not pretend deletion succeeded.
- TTL remains the final backstop.

### 7.2 Vault deletion

- Individual record deletion removes the ciphertext record.
- Full vault deletion removes the IndexedDB database and any in-memory keys.
- The user must confirm; the action is irreversible.
- Encrypted exports are outside ApplySmart's control; the user must delete them.

### 7.3 Retention after deletion

- Aggregated metrics with no job/session identifiers may remain.
- Redacted metadata logs may remain until their retention window, but must not contain content.
- Redis has no backups; no server-side copy should survive a restart.

---

## 8. Inference privacy

### 8.1 What the server sees

The AI service and inference engine see plaintext prompts containing resume/JD content. The
operator can, in principle, access host memory or instrument the service. ApplySmart does not claim
protection from a malicious operator.

### 8.2 Minimization before inference

Where practical:

- Remove contact details (email, phone, address, links) before extraction/generation unless the
  task needs them.
- Keep dates, employers, titles, skills, and achievements needed for analysis.
- Replace direct identifiers with placeholders in prompts where it does not harm the task.
- Do not send the session ID, cookie, IP, or user agent to the model.
- Do not include vault data that the user did not explicitly select for the job.
- Keep prompts scoped to the current job; no cross-session context.

Redaction is best-effort. Rare combinations of attributes can still re-identify a person; the
product must not claim anonymization.

### 8.3 Inference engine controls

- No prompt/response logging in Ollama/vLLM.
- No external telemetry from the inference engine.
- Pinned model and engine versions.
- Private network only.
- Context and generation limits.

**Native Ollama (owner workstation, Mode B, D-040):** inference is served by the owner's native Windows
Ollama, not a container. Prompts therefore cross the Docker bridge into the host process, where the
operator's host-level logging, swap, crash dumps, and model cache are outside ApplySmart's retention
controls. Required controls: engine debug/prompt logging disabled, Windows Firewall restricted to the
Docker subnet for TCP 11434, no model telemetry enabled, and no reuse of the development instance for
third-party data. Benchmark artifacts record only metadata and counts, never prompt text (§6.4, §6.5).
This remains a local single-operator deployment; the privacy claim is not extended to a hosted
environment.
- Concurrency limits.
- Prefix caching, if enabled, is process-local and must not cross sessions. Prefer disabling it
  unless a privacy review approves shared cache behavior.
- GPU memory is ephemeral but not guaranteed zeroized; document as residual risk.
- Model weights are operator-managed artifacts.

### 8.4 Prompt injection and data exfiltration

Uploaded content is untrusted data. The model has no network, shell, filesystem, or email tools in
the MVP. It cannot "send data" anywhere. Phase 2 tools require an allowlist and human approval.

---

## 9. OAuth and external integrations (Phase 2)

Not part of the MVP. When designed:

- Authorization Code + PKCE.
- Minimal scopes. Prefer `gmail.send` over broad mailbox access. `gmail.readonly` is a
  sensitive/restricted scope and requires a separate decision and Google verification assessment.
- Tokens stored in the encrypted vault where possible.
- No server-side refresh-token persistence in the MVP.
- Access tokens passed to the server per request, kept in memory, never logged.
- Explicit human approval for each send, bound to the exact recipient, subject, body hash, and
  one-time approval token.
- Revocation and disconnect flow.
- No background mailbox scanning without explicit user action.
- OAuth client secret stored server-side; never exposed to the browser.
- Open redirect and state/PKCE validation tests.

**OPEN:** Whether any Gmail integration can meet the privacy and policy requirements without
server-side token persistence. This is a Phase 2 decision.

---

## 10. Third parties and subprocessors

MVP default:

- No commercial LLM API.
- No analytics, advertising, or tracking.
- No external crash reporting.
- No external vector database.
- No payment processor.
- No email provider.
- Hosting/GPU provider (if any) is the operator's choice and must be disclosed in the deployment's
  privacy notice.

If a hosting provider is used, the operator must document:

- Data residency.
- Whether disk snapshots or memory dumps are taken.
- Whether the provider can access memory.
- Retention of network logs.
- Subprocessors.

---

## 11. User-facing notices (required copy)

The UI must include, at minimum:

1. **Server processing:** "ApplySmart processes your resume and job description on this server to
   generate results. It does not keep them after the job is cleaned up (normally within 30
   minutes)."
2. **No account:** "No account is required. Your session is anonymous and expires."
3. **Vault:** "The vault is encrypted in your browser. If you forget your passphrase, it cannot be
   recovered. Clearing browser data can delete the vault."
4. **Retention:** "Temporary results are deleted automatically. You can delete your session now."
5. **AI limitations:** "AI output can be wrong. Review every claim and keep only what you can
   support."
6. **Sensitive data:** "Do not upload government IDs, health data, or other sensitive information
   that is not needed for a job application."
7. **No zero-knowledge claim:** Avoid language that implies the server cannot see plaintext during
   processing.

---

## 12. Privacy guarantees and non-guarantees

### Guarantees the implementation must test

- No account or email is required.
- No persistent server-side resume/career database exists.
- Raw input is deleted at terminal job state.
- Results expire within the configured window (default 30 minutes).
- Redis has no persistence and no volume.
- Logs contain no payload content.
- The vault passphrase/keys are never transmitted to the server.
- Session deletion removes server-side job data or reports partial failure.
- No external telemetry or commercial LLM calls are made.

### Non-guarantees

- The server cannot see plaintext during processing.
- The operator is unable to access host memory.
- The model never memorizes or repeats data.
- Redaction makes data fully anonymous.
- The vault protects against XSS, malicious extensions, keyloggers, or a compromised browser.
- Browser storage is durable.
- A forgotten passphrase can be recovered.
- Deletion is instantaneous across all hardware, caches, and backups.
- Logs and metrics are content-free under every bug; tests must enforce this.

---

## 13. Privacy test plan

| Test | Requirement | Method |
|---|---|---|
| No payload in logs | NFR-PRIV-008 | Inject sentinel text; assert it never appears in logs/errors/metrics. |
| Redis TTLs | NFR-PRIV-005/006 | Inspect TTLs; fast-forward/expire; assert keys gone. |
| Raw input deleted at terminal | FR-JOB-007 | Inspect keys after success/fail/cancel/expire. |
| Session deletion | FR-SES-004, NFR-PRIV-007 | Delete; assert all binding keys gone or partial reported. |
| Cross-session isolation | NFR-SEC-003 | Two sessions; attempt status/result/cancel; expect not found. |
| No persistence | NFR-PRIV-012 | Restart Redis; assert no job/session data survives. |
| Vault no network | FR-VAULT-009 | Inspect requests; assert no passphrase/key/ciphertext sent. |
| Vault at rest | FR-VAULT-002 | Inspect IndexedDB; assert only ciphertext/header. |
| Vault lock | FR-VAULT-003 | Idle/manual lock; assert operations require unlock. |
| Vault deletion | FR-VAULT-005 | Delete record/vault; assert absent. |
| Redaction | NFR-PRIV-003 | Contact-detail fixtures; assert reduction before prompt. |
| Inference no logging | NFR-PRIV-008 | Configure engine; inspect logs; no prompt text. |
| External network | NFR-OBS-003 | Egress monitor; assert only approved hosts (none in MVP). |
| Browser vault export | FR-VAULT-006 | Round-trip; inspect bundle; assert encrypted. |
| Session expiry | FR-SES-005 | Expire session; assert 401/start-over and cleanup. |
| Evaluation dataset PII scan | NFR-EVAL-012 | Scan datasets/cards; assert no real identifiers. |
| Evaluation canary/split isolation | NFR-EVAL-003 | Assert canaries absent from outputs and held-out hashes unchanged. |
| Judge no external call | D-033 | Inspect judge requests; assert local inference only. |
| Artifact access | NFR-EVAL-014 | Assert no API route serves datasets or reports. |

Tests must use synthetic data only. Sentinel strings must not contain real personal information.

---

## 14. Incident response (privacy)

1. Stop the affected service if data exposure is ongoing.
2. Preserve minimal evidence without copying user payloads.
3. Determine the data classes, time window, and affected sessions (opaque IDs only).
4. Rotate service secrets and Redis credentials if compromised.
5. Delete ephemeral data and rebuild containers if integrity is uncertain.
6. Notify the owner and, if required by law, affected users. Because there are no accounts, user
   notification may be impossible; this must be documented in the legal notice.
7. Add a regression test and update `THREAT_MODEL.md` and `REVIEW.md`.

---

## 15. Open privacy decisions

| ID | Decision | Owner | Impact |
|---|---|---|---|
| OQ-005 | Argon2id parameters, library, and no-recovery policy | Owner/security | Vault security and UX |
| OQ-006 | Session/retention TTLs and legal basis | Owner/legal | Compliance and cleanup |
| OQ-011 | Browser/device support and accessibility | Owner | Vault compatibility |
| OQ-012 | Hosting jurisdiction and residency | Owner/legal | Privacy notice |
| OQ-014 | Project license | Owner | Distribution |
| OQ-019 | Recovery key for vault | Owner/security | Data-loss trade-off |
| OQ-021 | Whether hashed IP buckets are acceptable for abuse control | Owner/legal | Rate limiting |
| OQ-022 | Log/metric retention periods | Owner/operator | Operations and privacy |

No privacy requirement may be weakened to ship faster. Any change requires an updated decision and
an independent privacy review.
