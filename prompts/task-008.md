# T-008 — Anonymous session service and ownership guard

**Status:** `READY`
**Type:** Non-AI foundation (security-critical)
**Dependencies:** T-004 (`VERIFIED`), T-005 (`VERIFIED`), T-007 (`VERIFIED`)
**Decisions:** D-002 (server-side anonymous sessions), D-017 (retention defaults), D-012 (session binding
for internal calls), D-018 (no telemetry)
**Evaluation gate:** N/A — no AI behavior, model, prompt, dataset, or quality claim.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md` §2, §3.1, §3.2, §3.3, §3.8, §4, §6, §7.
2. `SPEC.md` FR-SES-001–006, NFR-SEC-002, NFR-SEC-003, NFR-PRIV-005/006/007/008, and §8.
3. `ARCHITECTURE.md` §5.1–§5.4 (create/read/delete flows), §6.2 (public tRPC surface), §15.1 (Redis
   keys), §16 (private Redis), §17 (configuration).
4. `PRIVACY.md` §3.2 (data classes), §4.3 (session deletion), §6.2 (retention schedule), §15.
5. `THREAT_MODEL.md` §5.1 (TM-001–TM-007), §6.1 (cross-session IDOR), and the test matrix rows for
   forged cookies, cross-origin mutation, and deletion.
6. `DECISIONS.md` D-002, D-012, D-017, D-018.
7. `NOTES.md` T-008, T-009, T-010, T-011, T-024.
8. `REVIEW.md` §5, §8.5, §8.6.
9. `.env.example`, `infrastructure/README.md`, `docker-compose.yml`.
10. `apps/web/src/server/config/env.ts`, `apps/web/src/server/config/parsers.ts`,
    `apps/web/src/server/trpc/init.ts`, `apps/web/src/server/trpc/router.ts`,
    `apps/web/src/server/trpc/caller.ts`, `apps/web/src/app/api/trpc/[trpc]/route.ts`,
    `apps/web/src/instrumentation.ts`, `apps/web/src/lib/version.ts`.
11. `apps/web/AGENTS.md` and the relevant guide under `apps/web/node_modules/next/dist/docs/` before
    writing App Router or `cookies()` code. This Next.js version differs from older versions; follow
    the installed documentation, not memory.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Objective

Implement the anonymous, server-side session system that every tool depends on:

- a server-generated 256-bit opaque session ID;
- a signed, `HttpOnly` cookie containing the ID and an HMAC signature, with no personal data;
- a Redis session record with idle TTL (12h) and an absolute cap (24h), refreshed safely;
- `session.ensure` and `session.delete` tRPC procedures (plus a minimal, server-testable deletion
  path);
- an ownership guard that every future job procedure must use, returning a non-enumerating
  `NOT_FOUND` for foreign resources;
- same-origin/CSRF checks for cookie-bearing mutations;
- a purge-call seam for the AI service, implemented as an interface stub in this task (T-024 makes it
  real).

No job endpoints, no rate limiting, no UI beyond a minimal deletion control, and no AI service change
are part of this task.

---

## 3. Requirements

| Requirement | What it demands |
|---|---|
| FR-SES-001 | No account, login, email, or personal identifier is required. |
| FR-SES-002 | Server-generated opaque high-entropy ID; `HttpOnly`, `Secure` in production, `SameSite=Lax` cookie with no personal data. |
| FR-SES-003 | Every resource access checks the owning session; a valid ID alone is insufficient. |
| FR-SES-004 | The user can delete the session and all server-side temporary data; deletion invalidates the cookie. |
| FR-SES-005 | Sessions expire after an idle period and an absolute maximum; expired sessions are unrecoverable. |
| FR-SES-006 | Sessions are created only through a server-issued flow; IDs are never accepted from query, body, or client-generated values. |
| NFR-SEC-002 | Cookie attributes; mutations require same-origin/CSRF checks. |
| NFR-SEC-003 | Ownership enforced on every access; cross-session access returns a non-enumerating not-found. |

Threats: TM-001 (cookie theft), TM-002 (fixation), TM-003 (CSRF), TM-004 (IDOR), TM-005
(enumeration), TM-006 (deletion leftovers), TM-007 (resurrection).

---

## 4. Authorized dependency (Manager decision)

You may add **exactly one** Redis client as a direct dependency of `apps/web`:

- choose either `redis` (node-redis) or `ioredis`;
- pin the **exact** version (no `^`, `~`, `latest`, or range);
- change only `apps/web/package.json` and the root `pnpm-lock.yaml` for this purpose;
- record the chosen package and exact version in the implementation report, with one sentence of
  justification.

No other dependency may be added, upgraded, or removed. If the install cannot complete (no registry
access), stop and report `BLOCKED` with the exact command and error. Do not vendor code, do not
hand-write a client, and do not shell out to `redis-cli`.

The Redis client must be created lazily and must never be constructed during `next build`. The build
must still pass with no Redis running and no secret set.

---

## 5. Scope

### 5.1 Session ID and cookie

- Session ID: 32 random bytes from a CSPRNG, encoded base64url (43 chars, 256 bits of entropy).
- Cookie name: `applysmart_session`. Value: `<sid>.<signature>` where
  `signature = base64url(HMAC-SHA256(sessionCookieSecret, sid))`.
- Cookie attributes: `HttpOnly`; `Secure` only when `APPLYSMART_APP_ENV=production`; `SameSite=Lax`;
  `Path=/`; `Max-Age` equal to the remaining absolute lifetime (seconds); no `Domain`.
- Verify the HMAC in constant time before any Redis lookup; a bad signature is treated as "no
  session", never logged, and never echoed.
- The cookie contains no timestamp, user data, or capability beyond the ID.
- A cookie value must be rejected if it does not parse exactly; do not fall back to a body/query
  value.

### 5.2 Redis record

- Key `sess:{sid}` (hash): `created`, `lastSeen`, `absoluteExpiry` (epoch seconds, or an equivalent
  documented representation).
- TTL: idle = `APPLYSMART_SESSION_IDLE_TTL` (default 12h); absolute cap =
  `APPLYSMART_SESSION_ABSOLUTE_TTL` (default 24h).
- Refresh on `ensure` and on successful validation: set the hash TTL to `min(idle, remaining
  absolute)`. Never extend past `absoluteExpiry`.
- A record whose `absoluteExpiry` has passed is treated as absent and deleted.
- If the record is missing, the cookie is invalid: the server creates a new session rather than
  trusting the presented ID (fixation defense).
- Use only the existing configured `APPLYSMART_REDIS_URL`; never log it, never embed credentials.
- No key contains PII. Only `sess:*` keys are written by this task.

### 5.3 tRPC procedures

- `session.ensure` (query or mutation, documented): returns `{expiresAt}` (ISO-8601 UTC). Creates or
  refreshes; sets the cookie on the response.
- `session.delete` (mutation): input `{confirm: true}` (strict object, literally `true`); returns
  `{status: "deleted" | "partial", retryAfter?}`. Deletes `sess:*` keys, invokes the purge seam, and
  clears the cookie (`Max-Age=0`, same attributes).
- Both are the only session procedures in this task. Do not add `job.*` stubs.
- Errors are user-safe codes (for example `E_SESSION_EXPIRED`, `E_UNAVAILABLE`) with no internal
  details; never return a stack trace or raw Redis error text.

### 5.4 Ownership guard

- A helper (for example `requireSessionOwnership`) that, given a session and a resource owner
  (the one-way session binding), returns a typed result and throws `TRPCError` with code `NOT_FOUND`
  for absent, expired, or foreign resources.
- The error message and shape must be identical for "does not exist" and "belongs to someone else".
- The guard must be the single entry point future `job.*` procedures use; document that rule in a
  docstring and test it with two real sessions.
- Session binding derivation: `HMAC-SHA256(internalHmacSecret, sid)` hex, matching
  `ARCHITECTURE.md` §15.1. No raw session ID may appear in the binding or in AI-facing payloads.
- `internalHmacSecret` is required in production and absent in development; when absent, derive a
  clearly documented development-only fallback binding that still never exposes the raw ID, or reject
  the operation with a user-safe error. Choose one, document it, and test it.

### 5.5 CSRF / same-origin

- Applies to cookie-bearing mutations (`session.delete` and any future mutation).
- If `Origin` is present, it must match `APPLYSMART_PUBLIC_ORIGIN` exactly (scheme, host, port).
- If `Origin` is absent, require `Sec-Fetch-Site: same-origin`; otherwise reject.
- Reject with a stable, user-safe error; never mutate state before the check passes.
- GET/query procedures must not mutate state.

### 5.6 Purge seam

- Define a `SessionPurgeClient` interface with `purgeSessionBinding(binding: string)`.
- Implement a no-op/local stub for this task that reports success and never performs network I/O.
- T-024 replaces it with the real internal call. Do not add `fetch` to the AI service, do not add HMAC
  headers, and do not create an AI route.
- `session.delete` reports `partial` if the seam throws.

### 5.7 Minimal deletion control

- A small server-rendered control or button that calls `session.delete` is permitted **only** inside
  an existing page shell. No new routes, no redesign, no client state management.
- If a UI addition would require touching more than the allowed paths, skip the UI and state in the
  report that T-028 owns it. The API and tests are the requirement.

---

## 6. Allowed paths

```text
apps/web/src/server/session/**
apps/web/src/server/trpc/**
apps/web/src/app/api/trpc/**
apps/web/src/app/(tools)/intake/**        (only a minimal deletion control, if feasible)
apps/web/package.json                     (authorized dependency only)
pnpm-lock.yaml                            (authorized dependency only)
apps/web/** (test files only)
reports/implementation/T-008.md
```

Nothing else. Do not modify `apps/web/src/server/config/**`, `.env.example`, `apps/web/Dockerfile`,
`docker-compose.yml`, `apps/web/next.config.ts`, `packages/**`, `services/ai/**`, planning documents, or
other prompts.

---

## 7. Numbered steps

1. Run `git status --short` and record it. Confirm the only pre-existing changes are the Compose
   files, prior reports, and Manager edits.
2. Read the installed Next.js docs for `cookies()`, route handlers, and server-only modules.
3. Add the authorized Redis client at an exact version; confirm `pnpm-lock.yaml` changes only for it.
4. Implement the session store abstraction: a Redis-backed store and an in-memory store used by
   tests. The Redis store must be constructed lazily.
5. Implement ID generation, cookie signing/verification (constant-time), attribute construction, and
   parsing.
6. Implement `ensureSession`, `deleteSession`, and TTL/absolute-expiry logic against a injectable
   clock.
7. Wire the tRPC context to the signed cookie and the session store; add the mutation origin guard.
8. Add `session.ensure` and `session.delete` to the router with strict inputs and user-safe errors.
9. Implement the ownership helper and the purge seam with a local stub.
10. Add the minimal deletion control only if it fits the allowed paths.
11. Write the required tests (§8), including negative paths.
12. Run every check in §8 and capture exact output.
13. Confirm `git status --short` shows only allowed paths.
14. Write `reports/implementation/T-008.md` using §11.
15. Stop. Do not start T-009, T-010, T-011, or T-024.

---

## 8. Required tests and commands

All tests must be deterministic, offline, and independent of a live Redis. Use the in-memory store and
an injectable clock. Do not weaken existing tests.

### 8.1 Unit and integration tests (Vitest)

Positive:

- `ensure` with no cookie creates a 256-bit ID, stores a record, and sets the cookie attributes
  (HttpOnly, SameSite=Lax, Path=/, Max-Age, no Domain; `Secure` only in production).
- `ensure` with a valid cookie and live record refreshes `lastSeen` and returns `expiresAt`.
- `delete` with `confirm: true` removes the record, clears the cookie, and returns `deleted`.
- Binding derivation is deterministic and never equals the raw session ID.
- Ownership helper returns success for the owning session.

Negative and adversarial:

- forged/unsigned/tampered/truncated cookie value → treated as no session; no record is trusted; no
  error leaks the value;
- cookie for a deleted or expired record → new session, never resurrection;
- expired idle TTL and expired absolute cap → unrecoverable (fake clock);
- absolute cap is not extended by repeated refreshes;
- `session.delete` with `confirm` missing, `false`, or extra fields → rejected;
- foreign resource → `NOT_FOUND` with the same message/shape as a missing resource;
- missing `Origin` without `Sec-Fetch-Site: same-origin` → rejected; mismatched origin → rejected;
  matching origin → allowed;
- purge seam throwing → `partial` status and cookie still cleared;
- GET/query does not mutate (no Redis writes);
- Redis-unavailable error path returns a user-safe error, not a driver message;
- log sentinel: a synthetic session ID, cookie value, HMAC secret, and Redis URL never appear in
  captured logs, errors, or thrown error messages.

### 8.2 Regression and gates

```powershell
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build     # must pass with no secrets and no Redis running
docker run --rm applysmart-ai:test
pnpm run verify:structure
```

Optional, only if a local stack is already running and no pull is needed:

```powershell
docker compose up -d
# exercise session.ensure / session.delete through the web app and inspect only key names and TTLs
docker compose down --volumes --remove-orphans
```

If you run the optional live check, inspect key existence and TTLs only; never dump session values, and
never print the cookie. If you cannot run it, report `NOT RUN` with the reason — the unit suite is the
required evidence.

### 8.3 Build-safety

- `next build` with `APPLYSMART_*` unset must pass (no module-level Redis construction).
- Confirm no client component imports the session module (boundary test or import scan).

---

## 9. Acceptance criteria

1. Session ID is 256-bit, server-generated, opaque, and base64url-encoded.
2. Cookie is signed, `HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` only in production, with `Max-Age`
   and no `Domain`; it carries no personal data.
3. A forged, unsigned, tampered, or truncated cookie is rejected without trusting the presented ID;
   no session fixation is possible.
4. Redis record exists with `created`, `lastSeen`, `absoluteExpiry`, idle TTL 12h, absolute cap 24h,
   and refresh never exceeds the absolute cap.
5. Expired (idle or absolute) sessions are unrecoverable and cleaned up.
6. `session.ensure` creates/refreshes and returns `expiresAt`; `session.delete` requires
   `confirm: true`, purges the record, clears the cookie, and reports `deleted`/`partial`.
7. Every mutation enforces same-origin/CSRF rules before any state change.
8. Ownership guard returns an indistinguishable `NOT_FOUND` for foreign and missing resources; two
   real sessions are tested.
9. No raw session ID or cookie value appears in logs, errors, bindings, or AI-facing payloads.
10. Only one authorized dependency added at an exact version; no other manifest change.
11. `next build` passes with no secrets and no Redis; no client bundle imports the session module.
12. Existing web 48 tests, lint, typecheck, build, AI suite (210 + 1 skipped), Ruff/mypy, and
    `pnpm run verify:structure` still pass.
13. Only allowed paths changed; no Git write command ran.
14. `reports/implementation/T-008.md` is complete and honest, including any `NOT RUN` check.

---

## 10. Privacy and security requirements

- Data handled: an anonymous random ID and its HMAC binding. No name, email, IP, User-Agent, or device
  fingerprint is stored.
- Storage: Redis `sess:{sid}` with TTL only; no persistence, no volume.
- Cleanup: idle/absolute expiry plus deletion; deletion clears the cookie.
- Secrets: `APPLYSMART_SESSION_COOKIE_SECRET` and `APPLYSMART_INTERNAL_HMAC_SECRET` are read through
  the T-004 config module; never logged or returned.
- Never log: cookie values, session IDs, bindings, Redis URLs, or request bodies.
- Do not store the raw session ID anywhere except the signed cookie and the `sess:` key name.
- No telemetry, analytics, or external calls; no AI service contact in this task.
- Tests use synthetic sentinels only, never `.env` and never real credentials.
- Threat/requirement mapping: TM-001–TM-007, FR-SES-001–006, NFR-SEC-002/003, NFR-PRIV-008.

---

## 11. Performance and evaluation requirements

- **Evaluation gate:** N/A. No AI behavior, model, prompt, or dataset. Do not create an evaluation
  result or claim accuracy.
- **Performance:** Session validation is one HMAC check plus at most one Redis round trip. Record
  measured p50 latency for `session.ensure` if you can measure it; label it an observation, not a
  target or guarantee.
- **Cost:** No cloud resources; local Redis only.

---

## 12. Environment constraints

- Windows host; Windows PowerShell 5.1 compatible commands. PowerShell 7 and the pinned Node 22
  toolchain remain unverified environment debt (`REVIEW.md` §8.6).
- Node commands run through the workspace `pnpm`; no Bash, `make`, or Unix-only paths.
- The dependency install may require registry access; if it is unavailable, stop and report
  `BLOCKED`.
- Never use host Python. AI tests run in `applysmart-ai:test`.
- Do not start Compose services unless already running; do not pull images or models.

---

## 13. STOP conditions

Stop immediately and report if:

- A dependency other than the single authorized Redis client is needed.
- The install cannot complete, or the lockfile would need a broader change.
- Session design would require a new decision (for example IP binding, JWT, or a session database).
- A secret or `.env` file is encountered. Do not open it.
- A change outside the allowed paths seems necessary.
- The AI service would need to be modified or called.
- An existing test, cookie attribute, or security control would need to be weakened.
- `next build` starts requiring Redis or secrets.
- Two-session ownership semantics cannot be tested deterministically offline.
- The task cannot be completed honestly in one session.

Report the blocker, evidence, options, and the decision needed. Do not guess.

---

## 14. Report format

Write `reports/implementation/T-008.md`:

```markdown
# Implementation Report — T-008

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was implemented and why, in 3–6 sentences.

## Session design
ID entropy, cookie format/attributes, Redis record shape and TTLs, refresh rule, binding derivation,
purge seam, ownership guard contract, origin rule.

## Files created or modified
- path — purpose

## Authorized dependency
- package@exact-version — justification; lockfile delta scope

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Tests
- Unit/integration — pass/fail, counts, list of negative cases
- Build safety (no secrets, no Redis) — pass/fail
- Web 48 tests/lint/typecheck/build — pass/fail
- AI suite + Ruff/mypy — pass/fail
- Structure verifier — pass/fail
- Optional live stack check — pass / NOT RUN (reason)

## Evaluation gate
N/A — no AI behavior. No accuracy or quality claim.

## Privacy and security review
What is stored, where, for how long, how it is deleted; sentinel evidence; what could still go wrong.

## Deviations from the task
None, or exact description and justification.

## Limitations, risks, and follow-ups
Origin-check edge cases, development binding fallback, T-009/T-010/T-011/T-024 handoffs, PS7/Node22
debt.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-009, T-010, T-011, and T-024 are separate tasks and are not authorized by this prompt.
