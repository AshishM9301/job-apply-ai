# T-002 — Web application bootstrap (T3 subset)

**Status:** `READY`
**Type:** Non-AI
**Dependencies:** T-001 (`VERIFIED`)
**Decisions required:** None. D-001 (monorepo, T3 subset, no Postgres/NextAuth/Prisma) and D-014 (tRPC
is internal, no public API) are `Accepted`.
**Evaluation gate:** N/A — no AI behavior is implemented and no model is called.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md`
2. `SPEC.md` §2, §5.2 (NFR-SEC-*), §5.6 (NFR-A11Y-*), §5.7 (NFR-DEV-*), §6
3. `ARCHITECTURE.md` §4 (boundaries), §6.2 (tRPC surface), §12 (evaluation isolation), §16
   (deployment), §17 (configuration), §18 (observability)
4. `PRIVACY.md` §2, §6.4
5. `THREAT_MODEL.md` §4, §5.1, §5.5
6. `DECISIONS.md` D-001, D-014, D-018, D-028
7. `NOTES.md` T-002
8. `REVIEW.md` §5
9. `reports/reviews/RV-001.md` (T-001 review, including the PowerShell 7 limitation)

If any document contradicts this prompt, stop and report the conflict. Do not improvise.

---

## 2. Objective

Bootstrap `apps/web` as the ApplySmart web application: Next.js App Router with strict TypeScript,
Tailwind CSS, a shadcn/ui-style base, a minimal tRPC router exposing only `system.health`, a plain
`/health` route, an accessible application shell, Vitest and Playwright tests, and a non-root
standalone production Dockerfile.

This task establishes the web build, test, and container pipeline. It does **not** implement product
features, sessions, AI calls, the vault, or business tRPC procedures.

---

## 3. Hard constraints

1. Do **not** implement sessions, cookies, auth, database, vault, AI service calls, job procedures, or
   tool pages. Those belong to later tasks.
2. Do **not** add a database, ORM, NextAuth, Prisma, Redis client, LangChain, model client, or any
   external service.
3. Do **not** add third-party scripts, analytics, telemetry, APM, crash reporting, or external fonts.
4. Do **not** create or modify `.env`, `.env.*`, credentials, keys, or certificates. This task needs
   no environment variables; if one seems necessary, stop and report it (T-004 owns configuration).
5. Do **not** edit planning documents (`README.md`, `AGENTS.md`, `SPEC.md`, `EVALS.md`,
   `ARCHITECTURE.md`, `PRIVACY.md`, `THREAT_MODEL.md`, `DECISIONS.md`, `NOTES.md`, `REVIEW.md`) or
   `prompts/`.
6. Do **not** run `git init`, `git add`, `git commit`, `git push`, `git reset`, `git clean`, or any
   destructive Git command. Read-only `git status`, `git diff`, `git log` are allowed.
7. Do **not** add a public API, API keys, or external integration.
8. Do **not** use floating versions (`latest`, `*`, `^`, `~`) for direct dependencies. Pin exact
   versions and commit the lockfile.
9. Do **not** open a browser or port beyond `127.0.0.1` for local testing.
10. Do **not** weaken or skip a test to get a green run. A test that cannot run is reported `NOT RUN`.

---

## 4. Allowed paths

```text
apps/web/**
packages/ui/**            (only if a shared primitive is genuinely needed; otherwise leave untouched)
package.json              (root: packageManager pin and optional convenience scripts only)
pnpm-workspace.yaml       (only if pnpm requires an approved build-script entry)
pnpm-lock.yaml
tsconfig.base.json        (only if the base needs an app-neutral adjustment)
.node-version
```

Everything else is out of scope, including `.github/`, `docker-compose.yml`, `services/ai/**`,
`packages/contracts/**`, `packages/encryption/**`, and all planning documents.

---

## 5. Authorized network access

This task explicitly authorizes **only** these network destinations, because installing and testing
the web stack requires them:

| Destination | Purpose |
|---|---|
| npm registry (`registry.npmjs.org` and its CDN) | `pnpm install`, Playwright npm packages |
| Official Playwright browser download hosts | `playwright install chromium` |
| Docker Hub / container registry for the pinned base image | `docker build` base image pull only |

Nothing else. No external fonts, analytics, model APIs, or other repositories. Do not fetch external
source code.

---

## 6. Required implementation

### 6.1 Versions and workspace

- Keep `.node-version` at a pinned Node 22 LTS version (currently `22.12.0`; change only with a
  recorded reason).
- Add `"packageManager": "pnpm@<exact-version>"` to the root `package.json`. Do not add root
  dependencies.
- `apps/web/package.json`:
  - name `@applysmart/web`, `private: true`, `version: "0.1.0"`.
  - Exact versions for every direct dependency and devDependency (no `^`/`~`).
  - Scripts: `dev`, `build`, `start`, `lint`, `typecheck`, `test`, `test:watch`, `test:e2e`.
  - `engines.node` matching `.node-version`.
- Commit `pnpm-lock.yaml`. A fresh `pnpm install --frozen-lockfile` must succeed.
- If pnpm blocks a required package build script, add **only that package** to an
  `onlyBuiltDependencies` list in `pnpm-workspace.yaml`, with the reason in the report. Never approve
  all scripts.
- Do not add a `.npmrc` (not in allowed paths). Use pnpm defaults.

### 6.2 Next.js application

- Next.js App Router, TypeScript, `src/` directory, ESLint, no `pages/`.
- `apps/web/next.config.ts`:
  - `output: 'standalone'`
  - `poweredByHeader: false`
  - `reactStrictMode: true`
  - Security headers for `/:path*` (see §6.6).
- `apps/web/tsconfig.json` extends `../../tsconfig.base.json` and adds Next-specific settings
  (`jsx: preserve`, `incremental`, the Next TypeScript plugin, `next-env.d.ts`, `.next/types`).
  `strict` stays enabled. Do not weaken `noUncheckedIndexedAccess`, `strictNullChecks`, or
  `noImplicitAny`.
- `apps/web/eslint.config.mjs` uses the Next.js flat config. No custom rule may disable type-aware
  safety globally; any `eslint-disable` needs a comment and report entry.
- `apps/web/postcss.config.mjs` and Tailwind CSS.
- `apps/web/src/app/layout.tsx`: `lang="en"`, metadata (`title: "ApplySmart"`, a short description),
  system font stack (no `next/font/google`), skip link, `header`/`nav`/`main`/`footer` landmarks.
- `apps/web/src/app/page.tsx`: an `h1` "ApplySmart", one short paragraph, a link to `/health`, and a
  small client component that calls `system.health` through tRPC and renders an accessible status
  line (`aria-live="polite"`).
- `apps/web/src/app/error.tsx`: client error boundary with a generic message and a reset button. It
  must not render the error message or stack.
- `apps/web/src/app/not-found.tsx`: generic 404 page.
- `apps/web/src/app/globals.css`: Tailwind import plus minimal design tokens (light/dark via
  `prefers-color-scheme`), visible focus styles, and reduced-motion handling.

### 6.3 shadcn/ui-style base

Create only what is used. A minimal base is:

- `apps/web/src/lib/utils.ts` with `cn()` (`clsx` + `tailwind-merge`).
- `apps/web/src/components/ui/button.tsx` following shadcn/ui conventions
  (`class-variance-authority`, `@radix-ui/react-slot` only if actually needed).

Do not add unused components. Do not add a component library dependency beyond these small, pinned
utilities. Do not touch `packages/ui` unless a genuinely shared primitive is required; explain it if
you do.

### 6.4 tRPC (internal)

- `src/server/trpc/init.ts`: `initTRPC.create(...)` with a user-safe error formatter. No transformer is
  required for this simple JSON payload; if one is added, pin it and justify it.
- Empty context for now (`createTRPCContext`). Do not read cookies, headers, or env secrets. T-008 owns
  sessions.
- `src/server/trpc/router.ts`:
  - `system.health` (public procedure) returns exactly
    `{ status: 'ok', service: 'web', version: string }`.
  - Export `AppRouter`.
  - No other business procedures.
- `src/server/trpc/caller.ts`: `createCallerFactory` for server-side unit tests.
- `src/app/api/trpc/[trpc]/route.ts`: `fetchRequestHandler` on `/api/trpc`, Node runtime. On error,
  return the tRPC error shape; never include stack traces, file paths, or internal hostnames.
- `src/trpc/react.tsx`: `createTRPCReact` + `httpBatchLink({ url: '/api/trpc' })` and a QueryClient
  provider. Mount it in the root layout.
- The version returned by `system.health` must come from one source of truth that matches
  `apps/web/package.json`.

### 6.5 `/health` route

`apps/web/src/app/health/route.ts`:

- `GET` returns HTTP 200 with
  `{ "status": "ok", "service": "web", "version": "<apps/web version>" }`.
- `Cache-Control: no-store`.
- `dynamic = 'force-dynamic'`.
- It must not expose environment values, dependency versions, uptime, memory, hostnames, Git SHA,
  session data, or stack traces.
- It must not call the AI service (none exists yet).

### 6.6 Security headers baseline

Apply to all responses:

```text
X-Content-Type-Options: nosniff
Referrer-Policy: strict-origin-when-cross-origin
X-Frame-Options: DENY
Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()
Cross-Origin-Opener-Policy: same-origin
Cross-Origin-Resource-Policy: same-origin
X-DNS-Prefetch-Control: off
```

- `X-Powered-By` must be absent.
- Do **not** add HSTS in local development; production TLS/HSTS is T-050.
- Do **not** ship a broken or permissive CSP. The strict CSP/Trusted Types work is T-045. If you add a
  CSP now, it must not use `unsafe-eval` in production and must be tested against the app; otherwise
  defer it and record that.

### 6.7 Dockerfile

- `apps/web/Dockerfile`, multi-stage (`deps`, `builder`, `runner`).
- Build context is the repository root (pnpm workspace lockfile). Add
  `apps/web/Dockerfile.dockerignore` (or an equivalent allowed-path file) and verify it is honored;
  never let `.env`, `.git`, `node_modules`, or reports enter the image.
- Base image pinned by digest (record it). Node 22.
- `corepack enable` with the pinned pnpm version; `pnpm install --frozen-lockfile`.
- `pnpm --filter @applysmart/web build`; copy the standalone output, `static`, and `public` as needed.
- Runtime: `NODE_ENV=production`, `PORT=3000`, `HOSTNAME=0.0.0.0`, `USER node` (non-root, uid 1000),
  `EXPOSE 3000`, `CMD ["node", "apps/web/server.js"]` (adjust to the actual standalone path).
- `HEALTHCHECK` using a Node one-liner against `http://127.0.0.1:3000/health` (no curl/wget
  dependency assumption).
- No secrets, `.env`, build args with secrets, or dev dependencies in the final stage.

---

## 7. Numbered steps

1. Run `git status --short` (read-only) and record it. The planning documents and T-001 scaffold are
   expected to be untracked; anything else unexpected means stop.
2. Run `pnpm run verify:structure` and confirm `STRUCTURE OK` (T-001 regression baseline).
3. Create `apps/web` with Next.js App Router, Tailwind, ESLint, and strict TypeScript.
4. Pin Node/pnpm and all direct dependency versions; generate and commit the lockfile.
5. Implement the layout, home page, error boundary, 404 page, and global styles.
6. Implement the shadcn-style base (`cn`, button) used by the page.
7. Implement the tRPC init, context, router (`system.health`), caller, route handler, and React
   provider.
8. Implement the `/health` route.
9. Configure security headers and disable `X-Powered-By`.
10. Add Vitest configuration and tests (§8).
11. Add Playwright configuration and smoke tests (§8).
12. Add the standalone Dockerfile and Dockerfile-specific ignore file.
13. Run the full command set in §8 and fix failures.
14. Build the image, run it on `127.0.0.1:3000`, check `/health` and the non-root user, then stop and
    remove the container.
15. Re-run `pnpm run verify:structure` and `git status --short`; confirm no planning document changed
    and no stray artifact exists.
16. Write `reports/implementation/T-002.md`.
17. Stop. Do not start T-003.

---

## 8. Tests and commands

Run from the repository root in Windows PowerShell 5.1 or PowerShell 7.

### Install and static checks

```powershell
pnpm install --frozen-lockfile
pnpm run verify:structure
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
```

### Unit tests (Vitest)

```powershell
pnpm --filter @applysmart/web test
```

Required cases:

- `system.health` caller returns `{ status: 'ok', service: 'web', version }`, and `version` equals
  `apps/web/package.json` version.
- An unknown procedure returns the tRPC `NOT_FOUND` code (no stack trace).
- The `/health` route handler returns 200, `Cache-Control: no-store`, the expected keys, and none of:
  `NODE_ENV`, a dependency version, a hostname, a Git SHA, `stack`, `uptime`.
- The home shell renders the `h1`, the skip link, and the `main` landmark (React Testing Library).

### Build

```powershell
pnpm --filter @applysmart/web build
```

Record the route table, First Load JS sizes, and build duration in the report. These are
measurements, not targets.

### Browser E2E (Playwright, Chromium)

```powershell
pnpm --filter @applysmart/web exec playwright install chromium
pnpm --filter @applysmart/web test:e2e
```

Required cases:

1. Home page loads; `h1` is visible; no console errors.
2. Keyboard: `Tab` from the top focuses the skip link; `Enter` moves focus to `main`.
3. `/health` returns 200 JSON with `status`, `service`, `version` and no internal fields.
4. The tRPC-driven status line eventually shows `ok`.
5. All network requests are same-origin (no external hosts). Fail on any cross-origin request.

### Container

```powershell
docker build -t applysmart-web:dev -f apps/web/Dockerfile .
docker run --rm -d --name applysmart-web-dev -p 127.0.0.1:3000:3000 applysmart-web:dev
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:3000/health
docker exec applysmart-web-dev id -u        # must not be 0
docker inspect --format '{{.Config.User}}' applysmart-web:dev
docker stop applysmart-web-dev
```

If Docker is not available or the base image cannot be pulled, report the container checks as
`NOT RUN` with the exact error. Do not report them as passing.

---

## 9. Acceptance criteria

1. `pnpm install --frozen-lockfile` succeeds from the committed lockfile; all direct versions are
   exact and recorded.
2. `lint` passes with no errors (any warning is documented).
3. `typecheck` passes with `strict` and `noUncheckedIndexedAccess` enabled.
4. Vitest unit tests pass.
5. `next build` succeeds with `output: 'standalone'`.
6. Playwright smoke tests pass, including the keyboard and same-origin assertions.
7. `/health` returns `status`, `service`, and `version` only, with `Cache-Control: no-store`.
8. `system.health` works through both the server caller and the HTTP tRPC endpoint; no business
   procedures exist.
9. Security headers from §6.6 are present; `X-Powered-By` is absent.
10. The Docker image builds, runs as a non-root user, serves `/health`, and is published only on
    `127.0.0.1`. If the environment cannot run Docker, this criterion is `NOT RUN` and the task is
    not reported as fully passing.
11. No third-party scripts, telemetry, external fonts, `.env`, secrets, or AI service calls.
12. `pnpm run verify:structure` still passes (T-001 not regressed).
13. No planning document was modified; no Git write command was run.
14. `reports/implementation/T-002.md` is complete and honest, with measured bundle/image sizes.

---

## 10. Privacy and security requirements

- No cookies, sessions, user data, or personal data are introduced. The only dynamic data is the
  health response.
- No payload logging. If you log errors, log an error code and request path only, never headers,
  cookies, or bodies.
- No external scripts, fonts, analytics, or telemetry.
- Do not expose dependency versions, environment values, hostnames, or stack traces in `/health`,
  tRPC errors, or the error page.
- Bind all local testing to `127.0.0.1`.
- The Docker image contains no secrets and runs as a non-root user.
- Treat all future user content as untrusted; do not add `dangerouslySetInnerHTML`.
- Do not add a permissive CSP that would have to be removed later.

Threats touched: TM-013 (debug route inventory), TM-016 (XSS rendering), TM-020/TM-034 (log leakage),
TM-031–TM-033 (supply chain/secrets). No privacy claim is made beyond this scope.

---

## 11. Performance and evaluation

- **Evaluation gate:** N/A. No AI behavior, model, prompt, or dataset is involved. Do not create an
  evaluation result or claim one.
- **Performance:** no latency or accuracy target is claimed. Measure and record:
  - `next build` duration;
  - the route table with First Load JS per route;
  - the production Docker image size;
  - the `/health` response time from the container (a single local observation, labeled as such).
- Do not present these measurements as benchmarks or guarantees.

---

## 12. STOP conditions

Stop and report to the Manager if:

- A dependency requires an external host outside §5, a private registry, or a credential.
- Docker is unavailable (continue the non-Docker work, report container checks `NOT RUN`, and set the
  recommended status to `PARTIAL` or `BLOCKED`).
- Playwright browser download fails (report E2E `NOT RUN`).
- Adding the web stack requires a decision not covered by D-001/D-014 (for example, a state library,
  a component framework, or a database).
- A planning document or contract would need to change.
- A secret, `.env` file, or real personal data is encountered.
- The T-001 structure verifier fails and cannot be fixed within allowed paths.
- A test fails and cannot be fixed without weakening it.
- The task cannot be completed honestly in one session.

Report the blocker, evidence, options, and the decision needed. Do not guess.

---

## 13. Report format

Write `reports/implementation/T-002.md`:

```markdown
# Implementation Report — T-002

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3-6 sentences.

## Files created or modified
- path - purpose

## Versions pinned
- Node, pnpm, Next.js, React, TypeScript, Tailwind, tRPC, Vitest, Playwright, Docker base image digest

## Commands run
- command - exact result and exit code

## Acceptance criteria
- [ ] AC-1 - evidence
...

## Tests
- Vitest - pass/fail, counts
- Playwright - pass/fail, counts
- Docker build/run - pass/fail/NOT RUN with reason

## Evaluation gate
N/A - non-AI task. No evaluation result is claimed.

## Measurements
- Build duration
- Route table and First Load JS
- Docker image size
- /health response time (single local observation)

## Privacy and security review
Headers, bind addresses, no secrets, no telemetry, container user.

## Deviations from the task
None, or exact description.

## Limitations, risks, and follow-ups
Known gaps and recommended next tasks. Do not start them.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-003 is a separate task and is not authorized by this prompt.
