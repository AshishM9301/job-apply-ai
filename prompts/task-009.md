# T-009 — Internal service authentication and request context

**Status:** `READY`
**Type:** Non-AI foundation (security-critical)
**Dependencies:** T-004 (`VERIFIED`), T-005 (`VERIFIED`), T-007 (`VERIFIED`)
**Decisions:** D-012 (HMAC-authenticated internal AI API on a private network), D-017, D-018
**Evaluation gate:** N/A — no AI behavior, model, prompt, dataset, or quality claim.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md` §2, §3.1, §3.2, §3.3, §3.8, §4, §6, §7.
2. `SPEC.md` NFR-SEC-005, NFR-SEC-006, NFR-SEC-015, and §8.
3. `ARCHITECTURE.md` §6.3 (internal FastAPI surface and signature), §6.5 (error taxonomy), §7 (job
   runtime context), §12 (evaluation isolation), §15.1 (`nonce:*` key), §16 (private networks), §17
   (configuration).
4. `PRIVACY.md` §6.2 (retention) and §9 (logging rules).
5. `THREAT_MODEL.md` §5.2 (TM-008–TM-014) and §6.4 (internal API replay).
6. `DECISIONS.md` D-012, D-017, D-018.
7. `NOTES.md` T-009, T-010, T-011, T-024.
8. `REVIEW.md` §5, §8.5, §8.6.
9. `.env.example`, `docker-compose.yml`, `infrastructure/README.md`.
10. `apps/web/src/server/config/env.ts`, `apps/web/src/server/session/**` (for the server-only module
    pattern), `apps/web/src/server/trpc/**`.
11. `services/ai/src/api/main.py`, `middleware.py`, `errors.py`, `readiness.py`,
    `services/ai/src/api/routes/health.py`, `services/ai/src/config/settings.py`,
    `services/ai/pyproject.toml`, `services/ai/Dockerfile`, `services/ai/tests/**`.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Authenticate every web → AI internal request with a shared-secret HMAC and request context:

- a server-only web signer that produces the four internal headers;
- a FastAPI middleware that verifies timestamp skew, nonce replay, signature, and raw-body hash
  before any route logic runs;
- a nonce store with a 60-second TTL (Redis in production, in-memory in tests);
- request-ID propagation that survives an auth failure;
- deterministic tests, including replay, tamper, skew, and cross-language signature vectors.

No job routes, no mTLS, no key-rotation automation, and no browser-facing behavior are part of this
task.

---

## 3. Requirements

| Requirement | What it demands |
|---|---|
| NFR-SEC-005 | AI, worker, Redis, inference, and metrics are not publicly exposed; only the edge publishes ports. |
| NFR-SEC-006 | Internal calls are authenticated and replay-resistant. |
| NFR-SEC-015 | Errors are user-safe; no stack traces, hostnames, prompts, or secrets. |
| D-012 | HMAC-SHA256 over timestamp, nonce, method, path, and body hash on the private network. |

Threats: TM-009 (reachable/unauthenticated internal API), TM-013 (debug surface), TM-014 (metrics
labels), plus replay from §6.4.

---

## 4. Authorized dependency (Manager decision)

You may add **exactly one** Redis client to the AI service:

- `redis` (redis-py, including its asyncio client);
- pinned to an **exact** version, mirroring the web app's `redis@6.4.0` where the Python client has a
  matching release;
- changing only `services/ai/pyproject.toml` and `services/ai/uv.lock`;
- recorded in the implementation report with the resolved version and one sentence of justification.

Do **not** add `fakeredis`, a mock library, or any other dependency. The nonce store must be an
interface with a Redis implementation and a deterministic in-memory implementation for tests.

If the install cannot complete (no registry access), stop and report `BLOCKED` with the exact command
and error. Do not vendor code and do not shell out to `redis-cli`.

After changing the Python dependencies you **must** rebuild the test image:

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
```

Record in the report that the image was rebuilt, and never report results from a stale image.

---

## 5. Scope

### 5.1 Canonical signing string

Both sides must implement exactly this construction (documented in one place and referenced by both):

```text
signature = lowercase_hex(
  HMAC-SHA256(
    secret,
    timestamp + "\n" + nonce + "\n" + method + "\n" + path + "\n" + lowercase_hex(SHA-256(raw_body))
  )
)
```

- `timestamp`: Unix seconds as a decimal string, no leading zeros.
- `nonce`: 16 random bytes encoded base64url without padding (22 characters).
- `method`: uppercase HTTP method.
- `path`: request path only, no query string, no fragment; query parameters are not covered (document
  this explicitly, and reject requests whose behavior depends on query parameters on this surface).
- `raw_body`: the exact bytes received; an empty body hashes as the SHA-256 of the empty string.

Headers (exact names):

```text
X-ApplySmart-Timestamp
X-ApplySmart-Nonce
X-ApplySmart-Signature
X-Request-ID
```

### 5.2 Web signer

- New server-only module under `apps/web/src/server/ai/`.
- Reads the secret through the T-004 config module (`Redacted`); never logs or returns it.
- API shape: given method, path, body bytes, and an optional injected clock/nonce generator, return the
  four headers. Defaults use `node:crypto` and `Date.now()`.
- No `fetch`, no base URL, no retries, no HTTP client in this task. Do not call the AI service.
- Must not be importable from a client component; add a boundary test or extend the existing scan.
- The module must be side-effect free at import (no Redis, no secret reads at module scope) so
  `next build` passes with no secrets set.

### 5.3 AI verification middleware

- New middleware that runs before route handlers for every `/internal/v1/*` path.
- Verification order (document it): presence of all headers → timestamp parse and skew → nonce shape
  → signature (constant time) → nonce claim. Do not claim the nonce before the signature is valid, so
  an attacker cannot burn a legitimate nonce.
- Skew: reject when `abs(now - timestamp) > 30` seconds, covering both past and future values.
- Signature: `hmac.compare_digest` on lowercase hex; never a plain `==`.
- Body hash must cover the exact bytes; do not rely on re-serialized JSON. Ensure request handlers can
  still read the body (wrap `receive` or pre-read and re-inject).
- Nonce: `SET nonce:{nonce} "1" NX EX 60`. A failed `SET` is a replay (reject). The 60-second TTL must
  cover the 30-second skew window.
- Redis unavailable must yield `503` with `E_UNAVAILABLE` (retryable), never a 500 with driver text.
- Rejections use `401` with the existing `E_UNAUTHORIZED` body and a generic message. Do not reveal
  whether the failure was signature, timestamp, or replay in the response body. A redacted internal
  reason code may be logged but must contain no signature, nonce, secret, path, or body.
- Exempt exactly `/internal/v1/health` and `/ready` (container healthcheck and readiness probes run
  without the secret). Document the exemption and prove every other path is protected. Do not exempt
  `/internal/v1/health` from anything else.
- Defensive body cap: reject bodies above a documented constant (1 MiB) with `413`
  `E_INPUT_TOO_LARGE` before hashing. Do not implement per-tool input limits here (T-024/T-030 own
  those).
- Do not log headers, bodies, prompts, URLs, signature material, or Redis connection strings.

### 5.4 Request context

- Reuse `RequestIdMiddleware`; ensure it runs before authentication so auth errors still carry
  `X-Request-ID`.
- Propagate a well-formed inbound `X-Request-ID`; generate one otherwise; never trust an
  arbitrary-length or malformed value.
- The verified request ID must be available on `request.state` to handlers and error responses.

### 5.5 Error behavior

- `401 E_UNAUTHORIZED` for missing/invalid/stale/replayed credentials.
- `413 E_INPUT_TOO_LARGE` for oversized bodies.
- `503 E_UNAVAILABLE` when the nonce store is unavailable.
- No stack traces, hostnames, secrets, or driver messages in any response.

---

## 6. Allowed paths

```text
apps/web/src/server/ai/**
apps/web/src/server/config/**            (only if a new safe accessor is genuinely required)
apps/web/** (test files only)
services/ai/src/api/**
services/ai/src/security/**
services/ai/src/config/**                (only if a safe accessor is genuinely required)
services/ai/tests/**
services/ai/pyproject.toml               (authorized dependency only)
services/ai/uv.lock                      (authorized dependency only)
packages/contracts/**                    (only if a shared constant/contract is required; run the drift check)
reports/implementation/T-009.md
```

Nothing else. Do not modify `docker-compose.yml`, `apps/web/Dockerfile`, `.env.example`,
`services/ai/Dockerfile` (unless the dependency install requires it — it does not), planning documents,
or other prompts.

---

## 7. Numbered steps

1. Run `git status --short` and record it (the tree is clean at HEAD `889e7b7`).
2. Add the authorized Redis client at an exact version and rebuild `applysmart-ai:test`.
3. Implement the shared canonical-string builder on the web side and the signer with injectable clock
   and nonce source.
4. Implement the AI-side canonical-string builder and constant-time verifier.
5. Implement the nonce store interface with Redis and in-memory implementations.
6. Implement the FastAPI middleware, wire it in `create_app`, and keep `/internal/v1/health` and
   `/ready` exempt.
7. Ensure request-ID ordering and propagation on auth failures.
8. Add the cross-language signature vector to both test suites.
9. Write the required tests (§8).
10. Run every check in §8 and capture exact output.
11. Confirm `git status --short` shows only allowed paths.
12. Write `reports/implementation/T-009.md` using §11.
13. Stop. Do not start T-010, T-011, or T-024.

---

## 8. Required tests and commands

All tests must be deterministic and offline. Use a fixed clock and the in-memory nonce store. Do not
weaken existing tests.

### 8.1 Web signer (Vitest)

- Fixed vector: fixed secret, timestamp, nonce, method, path, and body produce the exact expected hex
  signature.
- Changing any single input (method case, path, one body byte, timestamp, nonce) changes the signature.
- Empty body hashes correctly.
- Headers use the exact documented names and a 22-character base64url nonce.
- The secret never appears in thrown errors or logs (sentinel test).
- The module is not importable from a client component (boundary test).
- Importing the module performs no I/O and reads no secret at module scope.

### 8.2 AI middleware (Pytest in the container)

Positive:

- A request signed with the shared vector is accepted and reaches the route (200).
- A well-formed inbound `X-Request-ID` is echoed; a missing one is generated.
- `/internal/v1/health` and `/ready` work without any signature headers.

Negative:

- Missing any one header → 401 `E_UNAUTHORIZED`.
- Malformed timestamp, non-base64url nonce, or wrong-length signature → 401.
- Timestamp 31 s in the past or 31 s in the future → 401; 29 s in either direction → accepted.
- Tampered body, path, or method (signed for a different value) → 401.
- Replayed nonce within the window → 401 on the second request.
- Rejected signature does not consume the nonce (a subsequent correctly signed request with the same
  nonce still succeeds).
- Oversized body → 413 `E_INPUT_TOO_LARGE`.
- Nonce store unavailable → 503 `E_UNAVAILABLE`, no driver text.
- No response body, log line, or error contains the secret, signature, nonce, body text, or Redis URL.
- The middleware rejects before route side effects (assert the handler did not run).

### 8.3 Cross-language consistency

- The same literal vector (secret, timestamp, nonce, method, path, body) and the same expected hex
  signature appear in both the web and AI test suites.
- Record the vector and expected hex in the implementation report so a reviewer can recompute it.

### 8.4 Regression and gates

```powershell
docker build --target test -t applysmart-ai:test -f services/ai/Dockerfile services/ai
docker run --rm applysmart-ai:test
docker run --rm applysmart-ai:test sh -c ".venv/bin/ruff check .; .venv/bin/mypy"
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build     # with no APPLYSMART* variables set
pnpm run verify:structure
```

- AI suite must still report the previous 210 passed + 1 skipped plus the new tests.
- Web suite must still report the previous 84 passed plus the new tests.
- `next build` must pass with no secrets.
- If `packages/contracts/**` was touched, run
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check` and the
  contracts tests.

---

## 9. Acceptance criteria

1. The canonical string and header names exactly match `ARCHITECTURE.md` §6.3 and §5.1 above.
2. The web signer is server-only, secret-safe, side-effect free at import, and produces the four
   headers with a 22-character base64url nonce.
3. The AI middleware verifies all `/internal/v1/*` routes except `/internal/v1/health` and `/ready`.
4. Timestamp skew beyond ±30 s is rejected in both directions.
5. Signatures are compared in constant time and cover method, path, and the raw-body SHA-256.
6. Nonce replay is rejected via `SET NX EX 60`, and a rejected signature does not consume the nonce.
7. A nonce-store outage yields 503 `E_UNAVAILABLE`; oversized bodies yield 413 `E_INPUT_TOO_LARGE`.
8. Auth failures return 401 `E_UNAUTHORIZED` with no distinction between signature, timestamp, and
   replay, and still carry `X-Request-ID`.
9. No secret, signature, nonce, body, or Redis URL appears in logs, responses, or thrown errors.
10. The same cross-language vector passes in both suites and is recorded in the report.
11. Exactly one authorized dependency added at an exact version; the test image was rebuilt.
12. Existing web and AI suites, lint/typecheck, Ruff/mypy, build, and `pnpm run verify:structure` pass.
13. Only allowed paths changed; no Git write command ran.
14. `reports/implementation/T-009.md` is complete and honest, including any `NOT RUN` check.

---

## 10. Privacy and security requirements

- The shared secret is read through the T-004 config module and never logged, returned, or bundled
  into a client build.
- The signing string contains no user content beyond its hash; the raw body is hashed, never logged.
- Nonce keys are `nonce:{nonce}` with a 60-second TTL and no other data.
- No IP, user agent, session ID, or session binding is added to internal headers in this task.
- No telemetry or external calls; no model invocation.
- Tests use synthetic secrets and bodies only; never a `.env` or a real credential.
- Threat mapping: TM-009, TM-013, TM-014; NFR-SEC-005/006/015.

---

## 11. Performance and evaluation requirements

- **Evaluation gate:** N/A. No AI behavior or quality claim.
- **Performance:** HMAC adds one hash and one Redis `SET` per internal request. If you measure it,
  report it as an observation with `n`, not as a target or guarantee.
- **Cost:** No cloud resources.

---

## 12. Environment constraints

- Windows host; Windows PowerShell 5.1 compatible commands. PowerShell 7 and the pinned Node 22
  toolchain remain unverified environment debt (`REVIEW.md` §8.6).
- Python commands run only in the AI container; never with host Python.
- The dependency install needs registry access for one exact-pinned package; if unavailable, stop.
- Do not start Compose services or pull images/models.
- Do not use `--no-verify`, bypass hooks, or weaken a check.

---

## 13. STOP conditions

Stop immediately and report if:

- A dependency other than the single authorized Redis client is needed.
- The install cannot complete or would require a lockfile-wide change.
- The signature invariant cannot be implemented identically on both sides without a new decision.
- A secret or `.env` file is encountered. Do not open it.
- A change outside the allowed paths seems necessary.
- Job routes, rate limiting, or AI workflow code would need to change.
- An existing test, header, or security control would need to be weakened.
- `next build` starts requiring secrets or Redis.
- The task cannot be completed honestly in one session.

Report the blocker, evidence, options, and the decision needed. Do not guess.

---

## 14. Report format

Write `reports/implementation/T-009.md`:

```markdown
# Implementation Report — T-009

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was implemented and why, in 3–6 sentences.

## Authentication design
Canonical string, header names, skew, nonce TTL, comparison method, exemptions, body cap, error codes,
request-ID ordering, nonce-store interface.

## Files created or modified
- path — purpose

## Authorized dependency
- package==exact-version — justification; lockfile scope; image rebuild command and result

## Commands run
- command — exact result and exit code

## Cross-language signature vector
secret (synthetic), timestamp, nonce, method, path, body SHA-256, expected signature hex

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Tests
- Web signer tests — pass/fail, counts, negative cases
- AI middleware tests — pass/fail, counts, negative cases
- Cross-language vector — pass/fail
- AI suite + Ruff/mypy (rebuilt image) — pass/fail
- Web tests/lint/typecheck/build — pass/fail
- Structure verifier — pass/fail
- Not run — exact reason

## Evaluation gate
N/A — no AI behavior. No accuracy or quality claim.

## Privacy and security review
What the signature covers, what is stored, what is logged, what a failed auth reveals, and what could
still go wrong.

## Deviations from the task
None, or exact description and justification.

## Limitations, risks, and follow-ups
Key rotation, query-string coverage, readiness probe scope, T-010/T-011/T-024 handoffs, PS7/Node22 debt.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-010, T-011, and T-024 are separate tasks and are not authorized by this prompt.
