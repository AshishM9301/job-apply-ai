# T-010 — Privacy-preserving rate limiting, quotas, and abuse controls

**Status:** `READY`
**Type:** Web server security feature + deterministic tests (client IP privacy controls)
**Dependencies:** T-008 and T-009 (`VERIFIED`); T-004/T-005/T-007/T-011 (`VERIFIED` foundations)
**Owner decision:** OQ-021 approved 2026-12-16 → `DECISIONS.md` **D-042**
**Requirements:** FR-JOB-008, NFR-SEC-004, NFR-PRIV-005, NFR-PRIV-008, D-042; `THREAT_MODEL.md`
TM-014, TM-021, TM-049–TM-052; `PRIVACY.md` §6.2/§6.4/§6.6/§12/§13
**Evaluation gate:** Deterministic component, integration, adversarial, concurrency, rotation,
expiration, and privacy regression tests (Vitest, fake clock, in-memory store, injected fake Redis
client); no AI/model evaluation applies. Local `web` rebuild/redeploy verification required.

---

## 1. Read before editing

1. `AGENTS.md` — §3.1 (scope), §3.2 (privacy), §3.3 (security), §3.8 (tests), §3.9 (documentation
   ownership: the Coder writes implementation files and `reports/implementation/T-010.md` only; do
   **not** edit `NOTES.md`, `REVIEW.md`, task statuses, or planning documents).
2. This prompt, `DECISIONS.md` D-042, `PRIVACY.md` §2/§3/§6.2/§6.4/§6.6/§12/§13, `THREAT_MODEL.md`
   TM-014/TM-021/TM-049–TM-052, `ARCHITECTURE.md` §7.6/§15.1/§16.3/§17, `SPEC.md` §5.2/§5.3/§6,
   `NOTES.md` T-010/T-024/T-025/T-046/T-047.
3. Existing code you will build on (read-only unless in §4):
   - `apps/web/src/server/config/{env.ts,parsers.ts,env.test.ts}` — environment contract, `Redacted`
     wrapper, duration/positive-int parsers; `env.test.ts` checks every `WEB_ENV_NAMES` value is
     documented in `.env.example`.
   - `apps/web/src/server/session/{crypto.ts,store.ts,service.ts,types.ts,origin.ts}` — existing
     Redis client pattern (lazy connect), `deriveSessionBinding` (one-way session binding HMAC),
     `SessionStoreUnavailableError` style of user-safe storage errors, `MemorySessionStore` fake-clock
     pattern.
   - `apps/web/src/server/trpc/{init.ts,router.ts,caller.ts}` — context creation (`headers`,
     `responseHeaders`, `env`, injectable store/clock seams), error formatter, session procedures.
   - `apps/web/src/app/api/trpc/[trpc]/route.ts` — fetch adapter; `responseMeta`/HTTP headers wiring.
   - `apps/web/src/server/observability/{errors.ts,logger.ts,metrics.ts}` — safe error payload mapping,
     allowlisted structured logging, fixed-label metrics registry.
   - `apps/web/package.json` — `redis@6.4.0` and `zod` are already installed; **do not add or change
     dependencies/lockfile**.
   - `.env.example` — placeholders only; no real secrets.

If any document contradicts this prompt, stop and report the conflict.

---

## 2. Verified foundations you must build on

- Sessions: `deriveSessionBinding(sid, internalHmacSecret)` yields a 64-hex one-way HMAC of the
  session ID (never the raw SID); existing cookie/session service/TTLs and origin checks.
- Internal auth/config: `ServerEnv` is parsed/validated at startup; `Redacted` hides secrets from
  logging/serialization; production requires the listed secrets; test seams inject env/store/clock.
- tRPC: `createTRPCContext` returns `{ headers, responseHeaders, requestId, getSessionRuntime }`;
  `TOO_MANY_REQUESTS` is mapped to HTTP 429 by tRPC; existing `toSafeErrorPayload`/`toLogErrorCode`
  currently map a subset of TRPC codes. Session tests use `createServerCaller` with `MemorySessionStore`
  and a fake clock (no real Redis/network).
- There are **no job endpoints yet** (T-024/T-025 arrive later). T-010 builds and tests the reusable
  atomic limiter, config, and enforcement for existing public mutation/session paths, and exposes the
  documented job-submission quota API + active-cap hook that T-024/T-025 must call. Do not invent job
  routes/procedures in this task.

---

## 3. Objective

Implement D-042 privacy-preserving IP-based and session/global rate limiting for the web boundary:
HMAC-SHA-256 pseudonymous IP buckets with per-UTC-day derived keys, no raw-IP persistence/logging,
trusted-proxy-boundary validation, short-lived atomic Redis counters (with deterministic in-memory
equivalent), HTTP 429/503 safe retry responses, fixed-label metrics, and comprehensive deterministic
tests. No permanent tracking, no policy weakening, no new dependencies.

---

## 4. Allowed files

```text
apps/web/src/server/rate-limit/**        # limiter, IP canonicalization/HMAC, stores, policies, tests
apps/web/src/server/config/**            # env additions/validation + tests
apps/web/src/server/trpc/**              # context/middleware/procedure wiring + tests
apps/web/src/server/observability/**     # safe error-code mapping and fixed-label metrics only
apps/web/src/app/api/trpc/**             # HTTP adapter/headers wiring only if needed
apps/web/**                              # tests (including boundary/regression tests)
.env.example                             # documented placeholders for new env names
reports/implementation/T-010.md          # implementation report
```

**Nothing else.** No `apps/web/package.json`, no `pnpm-lock.yaml`, no new dependency, no `scripts/**`,
no `services/**` (unless a shared AI config contract is genuinely required — explain if so), no
`packages/contracts/**`, no `packages/encryption/**`, no vault/UI feature files, no
`docker-compose.yml` / `infrastructure/**` / Dockerfiles, no planning documents (`NOTES.md`,
`REVIEW.md`, `DECISIONS.md`, `SPEC.md`, `ARCHITECTURE.md`, `PRIVACY.md`, `THREAT_MODEL.md`,
`EVALS.md`, `AGENTS.md`), no Git write.

**Out of scope:** queue-depth cap/worker concurrency/job lifecycle (T-024), job tRPC procedures and UI
(T-025/T-028), CAPTCHA/proof-of-work, trusted proxy container implementation (T-050), raw-IP storage
or logging, IP geolocation, account/user tracking, changing session/cookie behavior, new crypto
primitives beyond Node `crypto` HMAC-SHA-256/SHA-256, Compose/Dockerfile changes.

---

## 5. Required design and behavior

### 5.1 Configuration (`.env.example` + `ServerEnv`)

Add and validate these variables (names are binding; update `WEB_ENV_NAMES`, parser, `toSafeSummary`,
and `.env.example` placeholders so the existing env documentation test passes). Values are validated
at startup; errors name variables only and never echo values. Secrets use `Redacted`.

| Variable | Default | Bounds / rules |
|---|---|---|
| `APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET` | none (dev/test may use an explicit documented non-production placeholder or injected test key) | ≥32 chars; **required in production**; never logged/serialized; no real secret in repo/Compose |
| `APPLYSMART_RATE_LIMIT_TRUST_PROXY` | `false` | strict `true`/`false`; only enable behind the trusted edge proxy boundary |
| `APPLYSMART_RATE_LIMIT_TRUSTED_PROXY_HOPS` | `1` | positive integer 1–8; meaningful only when trust mode is on |
| `APPLYSMART_RATE_LIMIT_IP_REQUESTS` | `120` | positive integer; default per-IP request allowance per window |
| `APPLYSMART_RATE_LIMIT_IP_WINDOW` | `60s` | duration 1 s–1 h (`parseDuration`); short-window max 1 h |
| `APPLYSMART_RATE_LIMIT_IP_DAILY` | `100` | positive integer (max 100000); per-IP-bucket daily job quota |
| `APPLYSMART_RATE_LIMIT_SESSION_ACTIVE` | `2` | positive integer (max 100); per-session active-job cap hook |
| `APPLYSMART_RATE_LIMIT_SESSION_DAILY` | `20` | existing variable; keep default 20/max 10000 |
| `APPLYSMART_RATE_LIMIT_GLOBAL_DAILY` | `1000` | positive integer (max 1000000); global daily submission-cap hook |

These are configurable abuse defaults, not evaluation thresholds. Document in `.env.example` that the
HMAC secret must be generated with a CSPRNG (e.g., `openssl rand -hex 32`) for production and left
empty in dev where the code uses a clearly non-production development fallback or injected test key.
Never add a real secret to Compose.

### 5.2 IP extraction, trusted-proxy boundary, and canonicalization (D-042)

Implement a pure, injectable IP/bucket module:

- **Trust off (default):** ignore all forwarding headers (`X-Forwarded-For`, `Forwarded`,
  `X-Real-IP`, proprietary headers). The client address is unavailable at this layer → use one shared
  explicit unknown bucket for all such requests. Do not use a raw header value as an address.
- **Trust on (`APPLYSMART_RATE_LIMIT_TRUST_PROXY=true`):** parse **only** `X-Forwarded-For`; ignore
  `Forwarded`, `X-Real-IP`, and any other header. Bound raw header length (e.g., ≤1024 bytes) and entry
  count (e.g., ≤16); split entries; require at least `TRUSTED_PROXY_HOPS` entries; the selected
  address is the entry `entries[entries.length - TRUSTED_PROXY_HOPS]` (right-most trusted hop). Every
  entry (or at minimum the selected entry and all right-side trusted entries — document the rule) must
  be a strict IP literal: no port, brackets, zone ID (`%`), whitespace, userinfo, URLs, or garbage.
  If missing, malformed, over limit, or fewer than the configured hops → shared unknown bucket.
  Never log or echo the header/entries. Multiple header lines (fetch joins with commas) use the same
  strict split rule. Add a helper/test proving spoofed left entries are ignored for hops=1 and that
  hops>1 selects the right entry.
- **Canonicalization:** validate IPv4 as strict dotted-quad; validate IPv6 literal and canonicalize
  (lowercase, compressed); normalize IPv4-mapped IPv6 (`::ffff:a.b.c.d`) to IPv4. Group IPv4 by the
  single address and IPv6 by its **/64 prefix** (zero the low 64 bits after canonical parsing) so a
  client cannot rotate privacy addresses inside one /64; shared IPv4/NAT/CGNAT clients share one
  bucket (per-session limits provide fairness). Unknown/unsuitable addresses map to one shared unknown
  bucket derived from a fixed constant, never from a raw input string.
- **Bucket derivation (HMAC-SHA-256 only, `node:crypto`):**
  - Master secret from config (production-required; dev/test explicit non-production fallback or
    injected test key). Never expose it.
  - Per-UTC-day subkey:
    `K_day = HMAC-SHA-256(K_master, "applysmart/rl-ip-key/v1|" + utcDayNumber)` (lowercase hex/bytes).
  - Bucket:
    `HMAC-SHA-256(K_day, "applysmart/rl-ip-bucket/v1|" + canonicalGroupedIp)` → lowercase 64-hex.
  - Epoch selection: the bucket's UTC day is the UTC day of the **window start** for short-window
    counters; a window crossing UTC midnight keeps the same epoch key/bucket until it expires. Daily
    quotas use the UTC-day window. Derive previous-day subkeys on demand only for overlapping windows
    (never persist subkeys). The master secret is never stored in Redis.
  - Master secret change is an operator event that resets counters; document this and test it as
    expected behavior (not a client-triggerable bypass).
- **Privacy:** raw IPs and forwarding-header values must never appear in Redis keys/values, logs,
  metrics labels, error messages, reports, or browser storage; bucket IDs must not appear in logs,
  metrics, or error messages. Keep bucket IDs in memory/key names only.

### 5.3 Atomic limiter, storage, and expiry

- Define typed policies/rules for scopes: `ip-request` (short window), `ip-daily`, `session-daily`,
  `global-daily`; enforce each rule with: key, limit, window start/end, TTL = remaining window
  (minimum 1 s; never a non-positive/untimed write). Validate all keys/identifiers strictly:
  - key form `rl:{scope}:{bucket}:{windowStart}`;
  - `scope` from the allowlist; `bucket` is 64 lowercase hex (IP-derived, session binding, or the
    fixed 64-hex global constant `0`×64); `windowStart` is an integer epoch second;
  - session scope uses the one-way session binding (never a raw sid); never accept arbitrary strings.
- **Atomic all-or-none consume across all applicable rules:** check every rule's current count against
  its limit; if all pass, increment each and set/refresh TTLs to its window end in one atomic operation;
  if any fails, increment nothing and return `retryAfterSeconds` (positive integer, ≤ window length).
  - Redis: a single Lua `EVAL` script over the rule keys/limits/TTLs (no partial writes); lazy Redis
    client creation following the existing session store pattern; map driver errors to a safe
    rate-limit-store-unavailable error without leaking URLs/keys/driver text.
  - Deterministic in-memory store for offline tests with an injectable clock and the same semantics.
  - **Fail closed:** on store failure, deny with a safe retryable error; never fall open.
- **Expiry hard limits:** short-window counters ≤1 h; daily counters ≤24 h aligned to UTC day; TTLs
  equal the remaining window; no persistent keys; no Redis volume.
- **Concurrency:** concurrent consumes from the same IP/session must not exceed limits; parallel
  requests at the boundary must allow exactly the remaining capacity. Provide deterministic
  concurrency tests for memory and injected Redis-client paths.

### 5.4 Combined limits, enforcement points, and quota API

- **Per-IP short-window request limit:** apply to the existing public mutation/session paths
  (`session.ensure`, `session.delete`) through reusable tRPC middleware/guard using the configured
  `APPLYSMART_RATE_LIMIT_IP_REQUESTS`/`APPLYSMART_RATE_LIMIT_IP_WINDOW`. Serving `system.health` and
  read-only queries must remain unaffected. Deletion/ensure behavior otherwise unchanged.
- **Combined atomic job-submission API (for T-024/T-025):** expose a typed server API that builds and
  consumes the applicable rules together atomically: `session-daily` (using validated session
  binding; limit `APPLYSMART_RATE_LIMIT_SESSION_DAILY`), `ip-daily` (using resolved IP bucket; limit
  `APPLYSMART_RATE_LIMIT_IP_DAILY`), `global-daily` (fixed global bucket; limit
  `APPLYSMART_RATE_LIMIT_GLOBAL_DAILY`), plus an optional active-jobs precondition/hook checked
  against `APPLYSMART_RATE_LIMIT_SESSION_ACTIVE` (the caller supplies the current active count or
  callback; no partial consume on rejection). Document this API and its intended call site for
  T-024/T-025 in the report; do not create job routes now.
- **Responses:** rate-limit rejection throws a typed TRPCError with code `TOO_MANY_REQUESTS`
  (HTTP 429) and user-safe message `"Too many requests. Try again shortly."`; error data includes a
  safe `retryAfterSeconds` (positive integer) and HTTP responses include `Retry-After` where the
  adapter supports response headers; no IP, header, bucket, key, limit policy, or internal detail is
  exposed. Limiter storage outage maps to a safe retryable `SERVICE_UNAVAILABLE` (HTTP 503) with
  generic `"The service is temporarily unavailable."` and retry hint (never 429 masquerading, never
  fail-open); extend the safe error mapping/log codes consistently (keep existing mappings/tests
  working; logs only error code/request ID).
- **Metrics/logs:** add a fixed-name/fixed-label rate-limit rejection counter (for example
  `rate_limit_rejections_total` with allowlisted scope/outcome labels) if it fits the existing
  registry; never include IP/bucket/session/header values. Any new log event uses allowlisted fields
  only (no IP/header/bucket/path/body). Assert with sentinels that raw IP and bucket IDs never appear
  in logs/metrics/errors/responses.

### 5.5 Test seam / DI

Allow tests to inject: env (`parseServerEnv` object), fake clock, in-memory or fake Redis rate-limit
store, and request headers. Production uses `getServerEnv`, real clock, and Redis when configured
(development no-Redis behavior should be safe and documented; tests must not require a live Redis).
Do not add production debug/test endpoints or hooks.

---

## 6. Required tests (all deterministic/offline; use synthetic IPs/sentinels only)

### 6.1 Component/unit

1. **Config:** defaults; every new variable parsed/validated by name only (bad boolean, hops 0/9,
   non-positive/oversized counts, window >1 h, malformed durations, short secret in production);
   production requires `APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET`; dev/test fallback allowed; secret is
   `Redacted` in `toSafeSummary` and never serialized; `.env.example` documents every `WEB_ENV_NAMES`.
2. **IP canonicalization/grouping:** valid/invalid IPv4; canonical IPv6 equivalence (compressed vs
   expanded/mixed case); IPv4-mapped IPv6 → IPv4; IPv6 /64 grouping (same /64 same bucket, adjacent
   /64 different); malformed/port/zone/brackets/whitespace/oversized/URL rejected to unknown bucket;
   unknown traffic shares one bucket.
3. **Trusted proxy/header adversarial cases:** trust off ignores `X-Forwarded-For`, `Forwarded`,
   `X-Real-IP`, multiple/duplicated/malformed values (all map to shared unknown bucket; spoofing cannot
   reset a bucket); trust on with hops=1 ignores spoofed leftmost values and selects right-most;
   hops=2 selects expected entry; fewer entries/invalid/oversized/too-many entries → unknown bucket;
   `Forwarded`/`X-Real-IP` ignored even when trust on; header values never appear in output/errors/logs.
4. **HMAC/rotation vectors:** known test secret + clock produce deterministic expected buckets
   (independent expected values computed from Node HMAC in the test); bucket stable within a UTC day,
   changes on next UTC day; same IP under different UTC days yields different buckets; no raw IP or
   subkey bytes in key names; derivation domains prevent cross-use.
5. **Rotation boundary:** a short window crossing UTC midnight (e.g., window=7 h starting 21:00 UTC,
   or another non-day-aligned window) uses the window-start epoch bucket for all its requests before
   and after midnight → total cannot exceed the limit; window after midnight starts new allowance;
   daily quota resets at UTC midnight as intended; master-secret change resets counters (documented);
   old-epoch keys expire at window end.
6. **Limit/expiry semantics:** allow exactly limit requests, reject limit+1 with positive bounded
   `retryAfterSeconds`; after advancing the fake clock past window end, requests allowed again; TTL
   per rule equals window end; short window >1 h rejected; daily window aligned to UTC day ≤24 h.
7. **Atomicity/all-or-none:** combined limits where one rule is exhausted → rejection consumes none of
   the other counters (assert counts unchanged after rejection); all rules pass → all increment.
8. **Concurrency:** parallel `Promise.all` consumes (memory store and deterministic injected Redis
   script/fake) at the limit boundary allow exactly the remaining capacity; no over-count; rejection
   does not consume capacity; active-jobs hook rejects when at/over cap without consuming daily quotas.
9. **Store outage:** failing store throws safe unavailable error; no details/keys/IP/URL leak; fails
   closed; normal path remains deterministic.
10. **Privacy regression:** raw IPv4/IPv6 sentinel and header sentinel never appear in Redis keys/
    values, memory-store state, serialized errors, logs (spy logger), metrics labels, or JSON
    responses; bucket IDs not logged/metricized; no cookies/localStorage/sessionStorage introduced;
    no `fetch`/network calls.

### 6.2 Integration/workflow

1. Via `createServerCaller` with `session.ensure` (and `session.delete` where appropriate): requests
   under the limit succeed and keep existing cookie/session behavior; the (N+1)th from the same
   bucket returns tRPC `TOO_MANY_REQUESTS` with safe message and `retryAfterSeconds`; a spoofed
   `X-Forwarded-For` with trust off does not reset/bypass; with trust explicitly enabled distinct
   valid right-most IPs get distinct buckets; advancing the fake clock resets the window.
2. Fail-closed path through tRPC: injected failing rate-limit store returns safe
   `SERVICE_UNAVAILABLE`/503-style error, never internal details; `system.health` still works.
3. Error formatter/HTTP mapping: `retryAfterSeconds` present safely in error data; `Retry-After`
   header produced by the HTTP adapter/formatter where configured; no stack/keys/IP/bucket leaked;
   existing error mappings (NOT_FOUND, FORBIDDEN, session errors) unchanged.
4. Job-quota API workflow (no job route): combined session-daily + IP-daily + global-daily consume;
   two sessions under one NAT IP each get their own session quota while sharing the IP/global daily
   count; active-jobs hook enforcement; rejection returns retryAfterSeconds; reset/expiry with fake
   clock; store outage fail-closed.
5. Existing regression suite: all current 27 files / 182 web tests remain green (update only tests
   whose setup explicitly needs the new injectable seam, without weakening assertions).

---

## 7. Commands and baselines (sequential; never concurrently)

```powershell
# 1. Web unit suite — five consecutive green runs (deterministic fake clock)
pnpm --filter @applysmart/web test        # x5; baseline >=27 files/182 tests plus new tests
pnpm --filter @applysmart/web typecheck   # exit 0
pnpm --filter @applysmart/web lint        # exit 0, 0 problems
pnpm --filter @applysmart/web build       # exit 0; routes include /vault

# 2. Browser E2E regression (unchanged flow; run once; final build after E2E restores next-env.d.ts)
pnpm --filter @applysmart/web test:e2e    # baseline 28 tests (or more if rate-limit E2E cases added)
pnpm --filter @applysmart/web build       # after E2E, restores apps/web/next-env.d.ts (MG-060-001)

# 3. Unchanged package/repository gates
pnpm --filter @applysmart/encryption typecheck
pnpm --filter @applysmart/encryption test                 # 6 files / 54 tests
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/generate-contracts.ps1 -Check
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/verify-structure.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1
$new = @(git ls-files --others --exclude-standard | ForEach-Object { (Resolve-Path $_).Path })
& powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/secret-scan.ps1 @new
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci/tests.ps1                 # 54/54
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline

# 4. Local deployment verification (required: web runtime change)
docker compose config --quiet
docker compose build web                  # exit 0; no registry pull beyond cached layers
docker compose up -d web                  # web only; do not rebuild unrelated services
docker compose ps                         # web/ai/redis healthy; restart counts 0; only 127.0.0.1:3000
Invoke-WebRequest -Uri http://127.0.0.1:3000/health -UseBasicParsing
Invoke-WebRequest -Uri http://127.0.0.1:3000/vault -UseBasicParsing
```

Baselines that must hold: web unit **≥182 existing tests all passing plus the new T-010 tests**, five
consecutive green runs; typecheck/lint/build exit 0; browser E2E **28 existing tests** (plus any new
ones) green; final `next build` after E2E restores `next-env.d.ts` clean (`MG-060-001`); encryption
typecheck exit 0 and 54 tests; contracts up to date; `STRUCTURE OK`; tree and explicit untracked secret
scans `OK`; CI fixture suite **54/54**; offline subset exit 0 with `secrets=pass`; no lockfile/manifest/
dependency change; no secret-scan allowlist/pattern change; only §4 files changed; no planning-document
edits; working tree clean of unexpected files. Avoid scanner-shaped identifiers
(`(api_key|secret|token|password)` followed by `:`/`=` and 16+ chars) — name variables `phrase`/`hmacKey`
etc. and keep the report free of value-like strings.

---

## 8. Privacy and security requirements (non-negotiable)

- **Never** persist, log, return, metric-label, or report explicit/raw IP addresses or forwarding-header
  values. Only in-memory canonicalization and ephemeral HMAC bucket IDs in Redis keys; bucket IDs never
  in logs/errors/metrics. Raw IP/bucket must not reach the AI service.
- HMAC-SHA-256 secret ≥32 chars, production-required, never defaulted to a real secret, never logged,
  never serialized (`Redacted`); daily subkeys derived in memory; no subkey storage.
- Trust mode off by default; never blindly trust `X-Forwarded-For` or other forwarding headers; strict
  validation/bounds/unknown-bucket fallback; no header reflection; production topology remains
  `web` unpublished behind the edge proxy (T-050 configures proxy overwrite/header hygiene).
- Every Redis rate-limit key has a positive TTL ending at its window; short windows ≤1 h; daily ≤24 h
  aligned UTC day; no Redis persistence; no permanent tracking; no cookies added.
- Combined session/IP/global quotas are atomic all-or-none; store outage fails closed with a safe
  retryable error; rejections are user-safe, value-free, and expose only `retryAfterSeconds`/`Retry-After`.
- Do not weaken existing origin/CSRF/cookie/session/ownership/error-sanitization protections or any
  existing test; do not add telemetry/third-party scripts; no external network calls in tests.
- Synthetic test inputs only; never open/print `.env` or real credentials; no real personal data.

---

## 9. Performance and evaluation gate

- Measure the incremental limiter cost informationally (for example in-memory consume and the Redis
  script invocation path with an injected/fake client; report operations/time and sample count if
  measured; no unmeasured production claim). Redis Lua runs in O(number of rules) per request.
- Evaluation gate: component (unit matrix §6.1) PASS; integration/workflow (§6.2) PASS; adversarial
  (spoofed headers/malformed/oversize/unknown bucket/outage/fail-closed) PASS; concurrency (exact
  capacity/atomicity) PASS; rotation (UTC day/midnight-spanning/master change) PASS; expiration (TTL/
  fake clock) PASS; privacy regression (raw IP/bucket not leaked) PASS; regression (§7 baselines) PASS;
  AI end-to-end **N/A**; ablation **N/A**. Any gate that cannot run is `NOT RUN` with a reason — never
  substitute a mock/single run or mark it passed.

---

## 10. Environment constraints

- Windows host, PowerShell 5.1-compatible commands; host Node 24 (pinned Node 22 remains unverified
  debt — record actual version); PowerShell 7 unavailable.
- No dependency install, no package/lockfile change, no registry pull beyond already-cached image
  layers, no model/browser download, no external network calls. `redis@6.4.0` and `node:crypto` are
  available; tests must not require a live Redis.
- Run unit suite, E2E suite, CI fixture suite, and offline subset sequentially; never run
  `scripts/ci.ps1 -Offline` concurrently with `scripts/ci/tests.ps1`.
- Do not edit Compose/Dockerfile/ports; do not touch the AI container; no host Python; Mode A remains
  default (mock).

---

## 11. Deployment and manual testing

This task changes the running web server, so after the code/tests are green rebuild/redeploy **web
only**:

```powershell
docker compose config --quiet
docker compose build web                  # cached layers; fail/report if a registry pull is needed
docker compose up -d web                  # only web recreated
docker compose ps                         # web/ai/redis healthy; restart counts 0; only 127.0.0.1:3000
Invoke-WebRequest -Uri http://127.0.0.1:3000/health -UseBasicParsing   # 200 JSON
Invoke-WebRequest -Uri http://127.0.0.1:3000/vault -UseBasicParsing    # 200
```

Do not modify Compose/Dockerfile/ports/volumes; do not rebuild ai/redis. The development Mode A stack
has no real rate-limit secret set: the documented non-production fallback or test injection must keep
it functional; production requires `APPLYSMART_RATE_LIMIT_IP_HMAC_SECRET`. Report exact commands, exit
codes, container states/restart counts/published ports, `/health` and `/vault` status. Leave the stack
running for owner testing. If the live stack cannot be rebuilt offline, stop and report instead.

---

## 12. Acceptance criteria

1. D-042 constraints implemented: HMAC-SHA-256 IP buckets with ≥32-char production-required secret,
   per-UTC-day derived keys, window-start epoch (no rotation reset of an in-flight window), no raw IP
   persistence/logging/return/metric label; IPv4, IPv4-mapped, IPv6-/64, shared NAT/CGNAT, unknown
   bucket handled; personalization/tracking absent.
2. Trusted-proxy boundary: forwarding headers ignored by default; only strict right-most
   `X-Forwarded-For` hop per configured trusted hops when explicitly enabled; other headers ignored;
   malformed/oversized/missing → shared unknown bucket; never reflected/logged; tests prove spoofing
   cannot bypass.
3. Atomic all-or-none limiter with Redis Lua (or equivalent) and deterministic in-memory store:
   per-IP short-window request limit enforced on public mutation/session paths; reusable combined
   job-quota API (session daily + IP daily + global daily + optional active-jobs cap hook) exposed for
   T-024/T-025; 429/`TOO_MANY_REQUESTS` with safe `retryAfterSeconds`/`Retry-After`; store outage
   fails closed with safe retryable 503-style error; queue/worker features not invented.
4. Short-lived Redis key format `rl:{scope}:{bucket}:{windowStart}` with allowlisted scope/validated
   bucket/window, TTL at window end (≤1 h short, ≤24 h daily aligned UTC day), no persistence; expiry
   tests prove counters vanish; no non-positive/untimed writes.
5. Required deterministic tests pass: config/defaults/redaction, IP canonicalization/grouping, header
   spoofing/trusted proxy, HMAC vectors/rotation boundary, limits/expiry, atomicity/all-or-none,
   concurrency (memory + injected Redis path), store outage fail-closed, tRPC integration/error/HTTP
   mapping, job-quota workflow with two sessions + NAT, privacy sentinel regressions; existing tests
   preserved.
6. All §7 baselines pass exactly; only §4 files changed; `.env.example` documents new placeholders
   only; no lockfile/manifest/dependency/Compose/Dockerfile/planning-doc change; no secret scan
   allowlist/pattern change; no Git write; tree and explicit untracked scans clean.
7. Local `web` rebuild/redeploy leaves `web`/`ai`/`redis` healthy with restart counts 0, only
   `127.0.0.1:3000` published, `/health` 200, `/vault` 200; no registry pull.
8. `reports/implementation/T-010.md` is complete and honest: design/config, key/rotation/retention
   details, enforcement points and API for T-024/T-025, commands/exit codes, 5× unit run table,
   E2E result, measurements, deployment evidence, limitations, no `VERIFIED` claim.

---

## 13. STOP conditions

Stop and report (do not weaken a gate or work around) if:

- a change outside §4, a new dependency, lockfile/manifest change, or Compose/Dockerfile edit seems
  necessary;
- a required secret/real credential or raw-IP storage/logging would be needed, or the HMAC design
  cannot meet D-042 without a new cryptographic decision;
- trusted-proxy validation cannot be implemented without trusting client headers or changing the
  network boundary (escalate the proxy design rather than weakening);
- atomic all-or-none consumption or fail-closed behavior cannot be achieved with available Redis/
  in-memory primitives, or Redis tests would require live network access;
- existing session/E2E/security tests can only pass by weakening assertions, adding retries/skips, or
  changing unrelated behavior;
- required tests/gates cannot run as specified, or the suite fails after a correct fix (report exact
  failure; do not rerun until green);
- a phrase, key, secret, or real personal data is encountered (never print it);
- the web image rebuild requires a registry pull or Docker/Compose/port/volume changes;
- the task cannot be completed honestly in one session.

---

## 14. Report format

Write `reports/implementation/T-010.md`:

```markdown
# Implementation Report — T-010

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## D-042 design implemented
- config table/defaults/bounds/secret handling/redaction
- IP canonicalization, IPv4-mapped/IPv6-/64/NAT/unknown bucket, trusted-proxy rules
- HMAC key derivation, window-start epoch rotation, master-rotation behavior
- limiter storage/schema/TTLs, atomicity/fail-closed, metrics/logging
- enforcement points and the combined job-quota API/active hook contract for T-024/T-025

## Files created or modified

## Commands run
- command — exact result/exit code
- five web unit runs (files/tests), E2E counts, build, gates, deployment

## Acceptance criteria
- [ ] AC-1 … AC-8 — evidence

## Test matrix
- component/unit, adversarial, concurrency, rotation, expiration, privacy,
  integration/tRPC, regression (with counts)

## Evaluation gate
- component / integration / adversarial / concurrency / rotation / expiry / privacy / regression;
  AI E2E N/A; ablation N/A; performance measurement if taken

## Privacy and security review
- what is stored where, what is never stored/logged, sentinel evidence, proxy boundary, residual risks

## Deployment evidence
- rebuild commands, container states/restart counts/ports, /health and /vault status, no registry pull

## Deviations

## Limitations, risks, and follow-ups
- single-host/Redis assumptions, shared-NAT tuning, proxy configuration owned by T-050, T-024/T-025
  integration follow-up, Node 22/PS7 debt, any unmeasured performance

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. Independent review and the Manager gate follow. Do not edit `NOTES.md`/`REVIEW.md` or mark
any status; the Manager consolidates review findings and records verification. T-024 and later tasks
are not authorized by this prompt.
