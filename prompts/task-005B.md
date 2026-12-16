# T-005B — Web production image build context includes workspace packages

**Status:** `READY`
**Type:** Infrastructure fix (Docker build context)
**Owner role:** Platform Coder
**Source finding:** `RV61-BLK-001` (BLOCKER for T-042, out of T-042's allowed files)
**Dependencies:** T-005A (`VERIFIED`), T-042/T-0421 at `59de1e8` (first web consumer of a workspace
package; T-0421 corrections are `VERIFIED`)
**Evaluation gate:** Reproducible image build (offline, cached base layers), container health, `/health` and
`/vault` served from the rebuilt image, runtime dependency presence in the standalone bundle, and unchanged
repository gates. No AI/model evaluation applies.

---

## 1. Read before editing

1. `AGENTS.md` — §3.1 (scope), §3.2 (secrets), §3.3 (security), §3.7 (dependencies/environment), §3.8,
   §5, §7.
2. `prompts/task-042.md` §11 (the deployment command T-042 was required to run) and
   `reports/implementation/T-042.md` "Deployment evidence".
3. `reports/reviews/RV-061.md` §14 (`RV61-BLK-001`), §13.
4. `apps/web/Dockerfile`, `docker-compose.yml` (`web` service), `pnpm-workspace.yaml`, `package.json`,
   `apps/web/package.json`, `packages/encryption/package.json`, `apps/web/next.config.ts`.
5. `reports/implementation/T-005.md` and `T-005A.md` for the accepted deployment verification pattern.

If a document contradicts this prompt, stop and report the conflict.

---

## 2. Problem statement (reproduced by the Manager)

`docker compose build web` exits 1:

```text
#15 11.06 Error: Turbopack build failed with 2 errors:
#15 11.06 Error: Module not found: Can't resolve '@applysmart/encryption'
#15 11.06 Error: Module not found: Can't resolve '@applysmart/encryption'
```

Root cause (verified by reading the Dockerfile): the build context is only partially copied.

- `deps` stage copies `package.json`, `pnpm-lock.yaml`, `pnpm-workspace.yaml`, and
  `apps/web/package.json`, then runs `pnpm install --frozen-lockfile --filter @applysmart/web...`.
  `packages/encryption/package.json` is never copied, so the workspace link cannot be created.
- `builder` stage copies `tsconfig.base.json` and `apps/web` only, then runs
  `pnpm --filter @applysmart/web build`. `packages/encryption` source is absent, so Turbopack cannot
  resolve `@applysmart/encryption`.
- `packages/encryption` is TypeScript source published through
  `"exports": { ".": "./src/index.ts" }` and depends on `hash-wasm@4.13.0`. The runtime standalone bundle
  must therefore contain the traced `hash-wasm` files.

The app already depends on this package (`apps/web/package.json` → `"@applysmart/encryption":
"workspace:*"`), and local `next build` passes; only the image build is broken. The running Mode A stack is
healthy but serves the pre-T-042 image (`/health` 200, `/vault` 404).

---

## 3. Objective

Make `apps/web/Dockerfile` produce a production image that includes the `@applysmart/encryption` workspace
package and its transitive runtime dependencies, so `docker compose up -d --build web` deploys `/vault`.

---

## 4. Scope and allowed files

```text
apps/web/Dockerfile          # build-context fix
.dockerignore                # optional; create only if it demonstrably helps, must not exclude build inputs
reports/implementation/T-005B.md
```

**Nothing else.** No `docker-compose*.yml`, no `infrastructure/compose/**`, no base-image change, no
`pnpm-lock.yaml` or manifest change, no dependency install/upgrade, no application code, no `scripts/**`,
no planning documents (`NOTES.md`, `REVIEW.md`, `DECISIONS.md`, `SPEC.md`, `ARCHITECTURE.md`, `PRIVACY.md`,
`THREAT_MODEL.md`, `EVALS.md`), no Git write.

**Out of scope:** any UI change, any Compose or networking change, publishing extra ports, switching to
a different package manager or Next output mode. The T-0421 code corrections (`RV61-SF-001`,
`RV61-SUG-001/002`) are already `VERIFIED`; do not redo them.

---

## 5. Required corrections

1. **Deps stage.** Copy `packages/encryption/package.json` (path-preserving) **before**
   `pnpm install --frozen-lockfile --filter @applysmart/web...`, so pnpm can link the workspace package.
   Keep `--frozen-lockfile`; never add `--no-frozen-lockfile`, `--prod=false` or a lockfile mutation.
2. **Builder stage.** Copy the workspace package sources the web build imports — `packages/encryption`
   (at minimum `package.json` and `src/**`; add `tsconfig.json` if the build needs it) — before
   `pnpm --filter @applysmart/web build`. Do not create cross-package copies by hand inside the image
   (`sed`/`cp` of built artifacts); keep the workspace layout intact.
3. **Stay maintainable.** Add a short comment listing the workspace packages the web app depends on, so a
   future `@applysmart/*` dependency updates this Dockerfile in the same change. Do not introduce a global
   `COPY . .` that defeats build caching or ships tests/secrets into the image.
4. **Preserve all accepted hardening.** Digested-pinned `node:22-alpine` base, non-root `USER node` in the
   runner, the existing `HEALTHCHECK`, `output: "standalone"` copy layout, `EXPOSE 3000` with Compose
   publishing only `127.0.0.1:3000`, no build args or secrets in layers.
5. **Optional `.dockerignore`.** Only if it keeps the build correct: it must not exclude
   `packages/encryption`, `apps/web`, `tsconfig.base.json`, `pnpm-workspace.yaml`, `pnpm-lock.yaml`, or the
   root `package.json`. Prove correctness with a clean build (see §6) and report the image/build-time delta.

---

## 6. Verification (run sequentially; report exact output and exit codes)

```powershell
docker compose config --quiet
docker compose ps
docker compose build web                  # must exit 0; no registry pull beyond cached layers
docker compose up -d web                  # web only; do not rebuild unrelated services
docker compose ps                         # web healthy, restart count 0
Invoke-WebRequest -Uri http://127.0.0.1:3000/health -UseBasicParsing
Invoke-WebRequest -Uri http://127.0.0.1:3000/vault  -UseBasicParsing
docker compose exec web sh -lc "ls node_modules/@applysmart/encryption node_modules/hash-wasm"
docker compose exec web sh -lc "node -e \"process.exit(0)\""
```

Acceptance evidence to capture:

- `/health` → 200 with `{"status":"ok","service":"web",…}`; `/vault` → 200 and the HTML contains the
  server-rendered vault page heading/opt-in copy (`Your vault`); the lifecycle controls hydrate on the
  client.
- `web` container healthy, restart count 0; published ports still only `127.0.0.1:3000`.
- `hash-wasm` and `@applysmart/encryption` present in the runtime image's `node_modules` (standalone
  tracing worked), or an equivalent proof that the runtime dependency tree resolves.
- `docker history` shows no secret-bearing build args; no environment dump in logs.
- `ai` and `redis` untouched/healthy (`docker compose ps`), no restart loops.
- No registry pull was needed; if Docker must pull a layer, stop and report instead (offline constraint).
- Repository gates: `scripts/ci/secret-scan.ps1` on the tree and on every untracked file,
  `scripts/ci/tests.ps1` (54/54), `ci.ps1 -Only structure,contracts,web,secrets,lockfile -Offline` (exit
  0), `scripts/generate-contracts.ps1 -Check`, `scripts/verify-structure.ps1` (`STRUCTURE OK`).
- Record build time and image size before/after (informational; no benchmark claim).

---

## 7. Privacy and security requirements

- No secrets, tokens, or environment dumps in build args, layers, `docker history`, or logs.
- Keep the non-root runner, digest-pinned base, read-only hardening assumptions, and the single loopback
  port.
- Do not copy the repository root into the image (that would ship `.git`, tests, or local data).
- Do not weaken the healthcheck, `USER node`, or Compose networking to make the build pass.
- No telemetry or network calls added to the image or build.

---

## 8. Acceptance criteria

1. `docker compose build web` exits 0 from the documented command, with no dependency or lockfile change
   and no registry pull beyond cached layers.
2. `docker compose up -d web` leaves `web` healthy (restart count 0), the rest of the stack healthy, and
   only `127.0.0.1:3000` published.
3. `/health` returns 200 and `/vault` returns 200 from the rebuilt image.
4. The runtime image resolves `@applysmart/encryption`/`hash-wasm`, proving standalone tracing.
5. All repository gates in §6 pass; only §4 files changed; tree and untracked secret scans clean; no Git
   write.
6. `reports/implementation/T-005B.md` is complete and honest (root cause, exact Dockerfile diff, commands,
   exit codes, health evidence, build time/size, limitations).

---

## 9. Deployment and owner testing

- This task's deliverable **is** the deployment fix: leave the rebuilt Mode A stack running for owner
  testing.
- Do not start Mode B/C, do not start a second inference server, do not download models, do not change
  Windows Firewall.
- Report the exact container states and the `/vault` status so the Manager can give the owner manual steps.

---

## 10. STOP conditions

Stop and report (do not work around) if:

- the fix would require a dependency, manifest, lockfile, Compose, base-image, or application-code change;
- the build needs a registry pull or a network fetch;
- passing the build requires `USER root`, a new published port, a disabled healthcheck, or any hardening
  removal;
- a `.dockerignore` would be needed to exclude anything the build legitimately requires;
- the image builds but `/vault` fails at runtime and the cause is application code (report it; that becomes
  a separate fix task, do not edit app code here);
- a secret or real personal data is encountered (never print it);
- the stack cannot be left healthy.

---

## 11. Report format

Write `reports/implementation/T-005B.md`:

```markdown
# Implementation Report — T-005B

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary

## Root cause
- deps-stage and builder-stage copy gaps; workspace package resolution; standalone tracing

## Dockerfile diff (summary)
- exact COPY lines added/changed, with the workspace-dependency comment

## Commands run
- command — exact exit code and key output (build, up, ps, health, /vault, dependency presence, gates)

## Acceptance criteria
- [ ] AC-1 … AC-6 — evidence

## Deployment evidence
- container states, restart counts, published ports, /health and /vault, build time, image size delta,
  "no pull required" confirmation

## Privacy and security review
- layers/args/history checked, non-root and digest preserved, single loopback port, no secrets

## Deviations

## Limitations, risks, and follow-ups
- future workspace packages must update this Dockerfile; image build remains outside the offline CI subset

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. Independent review of T-005B and the T-042 redeploy gate follow; T-043 and all later tasks are
not authorized by this prompt.
