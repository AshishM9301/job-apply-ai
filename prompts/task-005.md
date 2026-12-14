# T-005 — Docker Compose topology and network isolation

**Status:** `READY`
**Type:** Non-AI foundation
**Dependencies:** T-002 (`VERIFIED`), T-003 (`VERIFIED`), T-004 (`VERIFIED`)
**Decisions:** D-003, D-004, D-005, D-011, D-012, D-017, D-018 (accepted; no new decision is authorized)
**Evaluation gate:** N/A — no AI behavior, model, prompt, dataset, or quality claim.

---

## 1. Read before editing

Read completely:

1. `AGENTS.md` (especially §3.1, §3.2, §3.3, §3.7, §3.8, §7, §8).
2. `SPEC.md` NFR-SEC-005, NFR-SEC-007, NFR-PRIV-012, NFR-DEV-001, NFR-DEV-002, and §8 open questions.
3. `ARCHITECTURE.md` §2 (boundaries), §6 (runtime and data), §7.2 (Redis Streams), §12
   (evaluation isolation), §15.1 (Redis keys), §16 (deployment/topology/profiles), §17
   (configuration).
4. `PRIVACY.md` §6 (storage and retention) and §15 (open privacy decisions).
5. `THREAT_MODEL.md` §5.1, §5.2, §5.5, and the Redis/network threats.
6. `DECISIONS.md` D-003, D-004, D-005, D-009, D-011, D-012, D-017, D-018.
7. `NOTES.md` T-005, T-008, T-009, T-011, T-024, and §8.6 review debt in `REVIEW.md`.
8. `REVIEW.md` §5, §8.5, §8.6.
9. `.env.example`, `infrastructure/README.md`, `apps/web/Dockerfile`, `services/ai/Dockerfile`.
10. `apps/web/src/server/config/env.ts`, `apps/web/src/app/health/route.ts`,
    `services/ai/src/config/settings.py`, `services/ai/src/api/routes/health.py`.

If any document contradicts this prompt, stop and report the conflict. Do not resolve it by coding
around it.

---

## 2. Objective

Create the local Docker Compose topology for the mock profile:

- `web`, `ai`, and `redis` start and become healthy with no GPU and no model;
- `web` is reachable only on `127.0.0.1:3000` in development;
- `ai` and `redis` publish **no** host ports;
- `backend` and `inference` Docker networks are internal; only `web` joins the edge/backend boundary;
- Redis requires authentication, has no persistence, a memory cap, and no volume;
- healthchecks, restart policies, resource limits, non-root/read-only hardening, and
  `no-new-privileges` are defined;
- the mock profile is the default; Ollama and vLLM profiles are declared as stubs that never pull a
  model automatically;
- a PowerShell development script provides the documented `up`/`down`/`logs`/`status` workflow;
- no application behavior, prompt, model, schema, dependency, or contract changes.

**No worker service in this task.** T-024 adds it.

---

## 3. Hard constraints

1. Do **not** create, read, print, or modify `.env` or `.env.*` (other than reading `.env.example`).
   Never copy `.env.example` to `.env`.
2. Do **not** commit a real, realistic, or reusable credential. A clearly marked development-only
   Redis password placeholder is allowed only to exercise Redis authentication; it must be documented
   as non-production and must never be used outside local Compose.
3. Do **not** change application code, tests, manifests, lockfiles, contracts, prompts, or planning
   documents. Only the allowed paths below.
4. Do **not** add a dependency, package, image tag that is not already local, or a new external
   service.
5. Do **not** pull images, model weights, packages, or repositories from the network. Use only Docker
   images already present locally (`python:3.13-slim`, `node:22-alpine`, `redis:7.2`, and the existing
   `applysmart-*` images). If a build genuinely requires registry access, stop and report `BLOCKED`.
6. Do **not** mount the Docker socket anywhere.
7. Do **not** publish `ai`, `redis`, `worker`, `inference`, metrics, or any debug port. In development
   only `web` may publish `127.0.0.1:3000:3000`.
8. Do **not** enable Redis persistence (`save`, `appendonly`, RDB/AOF), mount a Redis volume, or add a
   backup/snapshot path.
9. Do **not** add telemetry, external logging, analytics, tracing, or a crash reporter.
10. Do **not** enable automatic model pull or download in any profile.
11. Do **not** weaken an existing test, healthcheck, security header, or privacy control.
12. Do **not** run Git write commands. Read-only Git commands only.

---

## 4. Allowed paths

```text
docker-compose.yml
infrastructure/**
scripts/dev.ps1
reports/implementation/T-005.md
```

Nothing else. Do not modify `apps/web/**`, `services/ai/**`, `packages/**`, `scripts/verify-structure.ps1`,
`scripts/generate-contracts.ps1`, `package.json`, `pnpm-lock.yaml`, `services/ai/uv.lock`, or any
planning document.

If a required change falls outside these paths, stop and report it. Do not silently widen scope.

---

## 5. Required topology

### 5.1 Services (mock profile)

| Service | Build/image | Networks | Host port | Notes |
|---|---|---|---|---|
| `web` | `apps/web/Dockerfile`, repository-root context | `edge`, `backend` | `127.0.0.1:3000:3000` in development only | Next.js standalone, non-root |
| `ai` | `services/ai/Dockerfile` runtime target, `services/ai` context | `backend`, `inference` | none | FastAPI, non-root, healthcheck |
| `redis` | pinned local Redis image | `backend` | none | Auth, no persistence, memory cap, no volume |

Declared but not started by the mock profile:

| Service | Profile | Notes |
|---|---|---|
| `inference-ollama` | `ollama` | Pinned local Ollama image if present; no automatic model pull; no host port |
| `inference-vllm` | `vllm` | Stub only if no local image exists; document that it is not runnable until the image and model are provided |

If an Ollama/vLLM image is not locally available, declare the profile and document the condition
instead of pulling it. `docker compose config` must still validate. Do not make the mock profile depend
on inference.

### 5.2 Networks

- `edge`: `web` only in this task (the production proxy is T-050).
- `backend`: `web`, `ai`, `redis`; `internal: true`.
- `inference`: `ai`; `internal: true`.
- No service uses `network_mode: host`.
- Only `web` publishes a port, bound to `127.0.0.1` in development.

### 5.3 Redis

- Authentication enabled with a development-only placeholder password passed through
  `APPLYSMART_REDIS_URL` (for example `redis://:<dev-only-value>@redis:6379/0`).
- Persistence disabled: `--save ""`, `--appendonly no`.
- Memory cap: a documented `--maxmemory` value and policy.
- No volume; use ephemeral container storage and/or `tmpfs` for Redis temporary files.
- Healthcheck uses `redis-cli` with `REDISCLI_AUTH` (not `-a` on the command line) so the password is
  not shown in process listings or logs.
- Unauthenticated access must be rejected.

### 5.4 Healthchecks and lifecycle

- `web`: `GET http://127.0.0.1:3000/health`.
- `ai`: `GET http://127.0.0.1:8000/internal/v1/health` from inside the container.
- `redis`: authenticated `PING`.
- `depends_on` uses `condition: service_healthy` where appropriate.
- `restart: unless-stopped` (or a documented equivalent).
- Bounded `start_period`, `interval`, `timeout`, and `retries`.
- Resource limits for `web`, `ai`, and `redis` (memory and CPU). Record the chosen values; no
  performance claim.

### 5.5 Hardening

- Images already run as non-root; do not override to root.
- `read_only: true` where the image supports it; use `tmpfs` for `/tmp`. If a service needs a writable
  path (for example a Next.js cache), document the exact exception and keep it minimal.
- `security_opt: ["no-new-privileges:true"]`.
- No Docker socket, no privileged mode, no host PID/network.
- Environment values are passed at runtime; nothing secret is baked into an image.

### 5.6 Environment contract

Use the names from `.env.example`; do not invent new variables. At minimum, the mock profile must set
development-safe values for:

- `APPLYSMART_APP_ENV=development`
- `APPLYSMART_LOG_LEVEL=INFO`
- `APPLYSMART_PUBLIC_ORIGIN=http://127.0.0.1:3000`
- `APPLYSMART_REDIS_URL=redis://:<development-only-placeholder>@redis:6379/0`
- `APPLYSMART_AI_INFERENCE_PROVIDER=mock`

Do not set production secrets. If a value is left unset in development, document why the service
still starts. Never dump the environment in logs.

### 5.7 PowerShell development script

`scripts/dev.ps1` must be Windows PowerShell 5.1-compatible and PowerShell 7-compatible in syntax:

- Actions: `up`, `down`, `logs`, `status` (or an equally simple documented interface).
- `up` uses `docker compose --profile mock up -d --build`.
- `down` uses `docker compose --profile mock down --volumes --remove-orphans` (no named data volumes
  exist; this must not delete repository files).
- Clear failure if Docker or `docker compose` is unavailable.
- No Bash, `make`, Unix-only paths, or secret values in output.
- Do not create `.env`.

---

## 6. Numbered implementation steps

1. Run `git status --short` and `git --no-pager log --oneline -10` (read-only) and record them.
2. Inspect `.env.example`, both Dockerfiles, the web/AI health routes, and existing local images.
3. Design and write `docker-compose.yml` with the topology, networks, volumes (none for Redis),
   profiles, healthchecks, limits, and hardening from §5.
4. Add any Compose override/profile files under `infrastructure/compose/` only if they reduce
   duplication. Do not duplicate the whole topology.
5. Write `scripts/dev.ps1` with the documented actions.
6. Update `infrastructure/README.md` with the runbook: prerequisites, commands, port/network matrix,
   profile behavior, Redis auth/persistence evidence, development-only placeholder warning, and
   troubleshooting (port in use, Docker unavailable, stale containers).
7. Validate with `docker compose config` and `docker compose --profile mock config`.
8. Build and start the mock profile. If a build needs registry access, stop and report `BLOCKED`; do
   not pull.
9. Run every check in §7 and capture exact output.
10. Confirm `git status --short` shows only the allowed paths.
11. Write `reports/implementation/T-005.md` using §9.
12. Stop. Do not start T-006, T-008, or a worker service.

---

## 7. Required tests and evidence

Run from the repository root in Windows PowerShell 5.1 (or PowerShell 7 if available). Record exact
commands and exit codes.

### 7.1 Configuration

```powershell
docker compose config
docker compose --profile mock config
docker compose --profile ollama config
docker compose --profile vllm config
```

- All must exit 0.
- `docker compose config` must show only the expected services, networks, and the single
  `127.0.0.1:3000` host binding.

### 7.2 Mock startup

```powershell
docker compose --profile mock up -d --build
docker compose --profile mock ps
```

- `web`, `ai`, and `redis` reach healthy.
- No `worker` or inference container starts in the mock profile.

### 7.3 Health and reachability

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:3000/health
docker compose exec -T ai python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/internal/v1/health', timeout=3).status)"
docker compose exec -T redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli PING'
```

- Web health returns 200.
- AI health returns 200 from inside the `ai` container.
- Redis `PING` returns `PONG`.
- Show `docker compose ps` and a host port check proving `8000`, `6379`, and `11434` are not listening
  on the host.

### 7.4 Redis security and retention

```powershell
docker compose exec -T redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli CONFIG GET save'
docker compose exec -T redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli CONFIG GET appendonly'
docker compose exec -T redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli CONFIG GET maxmemory'
docker compose exec -T redis sh -c 'redis-cli PING'
```

- `save` is empty and `appendonly` is `no`.
- `maxmemory` matches the documented cap.
- The unauthenticated `PING` is rejected with `NOAUTH` (record the exact response; do not hide it).
- No Redis volume or host path exists in `docker compose config`.

### 7.5 Restart and cleanup

```powershell
docker compose --profile mock restart
docker compose --profile mock ps
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:3000/health
docker compose --profile mock logs --no-color
docker compose --profile mock down --volumes --remove-orphans
```

- Services return to healthy after restart.
- Logs contain no development-only Redis password, no payload, no environment dump, and no stack
  trace with internal hostnames.
- `down` removes the containers and networks cleanly; no repository file is deleted.

### 7.6 Regression

Because this task changes no application code, the existing gates must still pass:

```powershell
pnpm --filter @applysmart/web test
pnpm --filter @applysmart/web lint
pnpm --filter @applysmart/web typecheck
pnpm --filter @applysmart/web build
docker run --rm applysmart-ai:test
pnpm run verify:structure
```

Do not rebuild or retag `applysmart-ai:test`; use the existing image. If it is missing, report
`NOT RUN` with the reason and set the report status to `BLOCKED`, not `PASS`.

### 7.7 Negative paths

- `docker compose config` fails clearly if a required interpolation is missing (demonstrate with a
  temporary shell-only environment override; do not create `.env`).
- A second `web` instance on the same port fails clearly (or the dev script reports the conflict).
- `scripts/dev.ps1` reports a clear error when Docker is unavailable (simulate without changing the
  host if possible; otherwise document why it was not reproduced).

---

## 8. Acceptance criteria

1. `docker-compose.yml` defines `web`, `ai`, and `redis` with the required networks, profiles,
   healthchecks, restart policies, and resource limits.
2. `docker compose --profile mock up --build` starts `web`, `ai`, and `redis` healthy without a GPU
   or model.
3. Only `web` publishes a port, and only on `127.0.0.1:3000` in development.
4. `ai`, `redis`, and inference publish no host ports; `backend` and `inference` are internal.
5. Redis requires authentication, has no persistence, a memory cap, and no volume.
6. No real credential, `.env`, or secret exists in the repository or in an image.
7. Healthchecks and restart behavior are demonstrated; logs contain no secrets or payloads.
8. The mock profile is the default; Ollama/vLLM profiles are declared without automatic model pulls
   and without breaking `docker compose config`.
9. `scripts/dev.ps1` works on Windows PowerShell 5.1 and does not require Bash or `make`.
10. Existing web and AI suites, lint/typecheck, Ruff/mypy, and `pnpm run verify:structure` still pass.
11. Only the allowed paths changed; no Git write command ran.
12. `reports/implementation/T-005.md` is complete and honest, including any check that was
    `NOT RUN`.

---

## 9. Privacy and security requirements

- Private networks: no public AI, Redis, worker, inference, or metrics surface.
- Redis is ephemeral: no RDB/AOF, no volume, TTL-bound data only (TTL enforcement itself is T-011).
- No Docker socket, privileged mode, host networking, or host PID.
- Non-root, `no-new-privileges`, read-only root filesystem where feasible, `tmpfs` for `/tmp`.
- Secrets are runtime environment values only; the development-only Redis placeholder is documented
  as non-production and is never used in an image or a real deployment.
- No telemetry, external log shipping, or third-party script.
- Do not log request bodies, prompts, resumes, job descriptions, tokens, cookies, or environment
  dumps.
- Threat/requirement mapping: NFR-SEC-005, NFR-SEC-007, NFR-PRIV-012, NFR-DEV-001, NFR-DEV-002;
  TM-009, TM-013, TM-020, TM-033, TM-034.

---

## 10. Performance and evaluation requirements

- **Evaluation gate:** N/A. This is non-AI infrastructure. Do not create an evaluation result, model
  accuracy claim, or benchmark report.
- **Performance:** Record cold-start and healthy time for the mock profile in the implementation
  report. Do not claim a product latency or throughput target.
- **Cost:** No cloud resources. Record local container memory limits; do not estimate production cost.
- **Mock limitation:** The mock provider proves wiring only. It is not model-quality evidence.

---

## 11. Environment constraints

- Windows host with Docker Desktop and WSL2; use `docker compose` directly.
- Windows PowerShell 5.1 is available; PowerShell 7 may be absent. The script must be PS 5.1
  compatible, and PS 7 remains **NOT VERIFIED** environment debt (see `REVIEW.md` §8.6).
- Node 22 is the pinned web runtime; the host may run a newer Node. This task does not close the Node
  22 toolchain debt.
- Do not access the network unless Docker requires a local image that is already present. If a build
  needs registry access, stop and report the exact image/package and the authorization needed.
- Python commands run inside the AI container; never with host Python.

---

## 12. STOP conditions

Stop immediately and report to the Manager if:

- Docker or `docker compose` is unavailable.
- A build needs network access, a new image, a model download, or a package install that the task does
  not authorize.
- A real secret or `.env` file is encountered. Do not open it.
- A service would need a public port, host networking, privileged mode, or the Docker socket.
- Redis persistence, a volume, or a backup path seems necessary.
- A worker service or application code change seems necessary.
- A planning document, contract, schema, dependency, or lockfile would need to change.
- An existing test, healthcheck, or security control would need to be weakened.
- The task cannot be completed honestly in one session.
- `pnpm run verify:structure` fails, or an existing suite fails for a reason not caused by this task.

Report the blocker, evidence, options, and the decision needed. Do not guess.

---

## 13. Report format

Write `reports/implementation/T-005.md`:

```markdown
# Implementation Report — T-005

## Status
IMPLEMENTED | PARTIAL | BLOCKED

## Summary
What was built and why, in 3–6 sentences.

## Topology
Services, images, networks, profiles, host ports, healthchecks, resource limits, hardening.

## Files created or modified
- path — purpose

## Commands run
- command — exact result and exit code

## Acceptance criteria
- [ ] AC-1 — evidence
...

## Tests
- Compose config — pass/fail
- Mock startup — pass/fail, healthy time
- Health/reachability — pass/fail
- Redis auth/persistence/memory — pass/fail
- Port scan — pass/fail
- Restart/cleanup — pass/fail
- Log scan — pass/fail
- Web/AI regression — pass/fail, counts
- Structure verifier — pass/fail
- Not run — exact reason

## Evaluation gate
N/A — non-AI infrastructure. No model-quality or benchmark claim.

## Privacy and security review
Networks, ports, Redis, secrets, non-root/read-only, logs, cleanup.

## Deviations from the task
None, or exact description and justification.

## Limitations, risks, and follow-ups
Known gaps, profile stubs, deferred worker/T-024, Node 22/PS 7 debt, recommended next tasks.

## Recommended next status
IMPLEMENTED | PARTIAL | BLOCKED. Do not write VERIFIED.
```

Then stop. T-006, T-008, and T-024 are separate tasks and are not authorized by this prompt.
