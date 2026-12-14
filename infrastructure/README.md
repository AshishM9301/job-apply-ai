# infrastructure

Purpose: Docker Compose, proxy, and deployment hardening assets (T-005).

Ownership: Platform Coder.

This directory owns Compose and deployment hardening assets. See the local
runbook below. No proxy or production deployment is included (T-050).

## Environment contract

The canonical variable list with purpose, format, requirement, and defaults is
`.env.example` at the repository root. It contains placeholders only; never commit a
real `.env` or a secret.

Conventions:

- Shared variables use `APPLYSMART_<NAME>` and the same name in both services.
  Web-owned variables also use `APPLYSMART_<NAME>` (e.g. `APPLYSMART_PUBLIC_ORIGIN`);
  AI-only variables use `APPLYSMART_AI_<NAME>`.
- `APPLYSMART_WEB_<NAME>` is reserved for a future collision with a shared name
  (Manager decision, T-004A). The web module reads exactly the `.env.example` names.
- Unknown `APPLYSMART_AI_*` variables are rejected by the AI service with an error
  naming the variable. Other unknown variables are ignored by the web service,
  since a shared environment may carry AI-only or unrelated names.
- Secrets are never given real defaults, are never logged, and are redacted
  (`[REDACTED]`) in startup summaries. URL userinfo is stripped before logging.
- Validation errors name variables only, never values.

### Duration and integer vectors

Both services implement the same semantics and test the same vectors:

| Vector | Expected |
|---|---|
| `90s`, `30m`, `12h`, `1d` | accepted: 90, 1800, 43200, 86400 seconds |
| `45` (string or integer) | accepted: 45 seconds |
| ` 90s ` | accepted: surrounding whitespace trimmed |
| `0`, `0s`, `0` (integer) | rejected: must be positive |
| `-5`, `-1` (integer) | rejected: must be positive |
| `abc`, `10w`, `1.5h`, empty string | rejected: malformed |
| more than one year (31,622,400 s) | rejected: documented maximum |

Positive integers are bounded per variable (for example the web daily quota is
1–10,000). See `.env.example` for each variable's bound.

Both services read this contract:

- AI: `services/ai/src/config/settings.py` (with `config/durations.py`).
- Web: `apps/web/src/server/config/env.ts` (with `parsers.ts`).

Compose and deployment wiring arrive in T-005 and later tasks.

## Inference provider settings (T-014)

Placeholders only; see `.env.example` for the full contract.

| Variable | Placeholder | Meaning |
|---|---|---|
| `APPLYSMART_AI_INFERENCE_PROVIDER` | `mock` | `mock` or `ollama`; `vllm` is deferred (D-009) |
| `APPLYSMART_AI_INFERENCE_BASE_URL` | `http://inference:11434` | Required when the provider is not mock |
| `APPLYSMART_AI_INFERENCE_MODEL` | `<model-id>` | Required when the provider is not mock |
| `APPLYSMART_AI_INFERENCE_TIMEOUT` | `90s` | Per-call timeout |
| `APPLYSMART_AI_JOB_DEADLINE` | `240s` | Job deadline |
| `APPLYSMART_AI_INFERENCE_MAX_RETRIES` | `0` | Bounded retries (0..2) for retryable errors |
| `APPLYSMART_AI_INFERENCE_RETRY_BACKOFF_MS` | `200` | Backoff per attempt (max 5000) |

The `mock` provider is deterministic test infrastructure, never model-quality
evidence. Provider errors never include prompts, outputs, URLs, or exception text.

## Local mock topology runbook (T-005)

### Prerequisites and commands

Docker Desktop with Compose v2 and locally available images (`redis:7.2`,
`node:22-alpine`, `python:3.13-slim`, the built web/AI images). No GPU, model,
registry pull, or `.env` file is required. From the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 up
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 status
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 logs
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 down
```

The script sets shell-only development defaults and never prints a secret.
Equivalent direct commands use `docker compose up -d --build`. The base services
(`web`, `ai`, `redis`) are always on: plain `docker compose up` starts the
mock-capable stack. The `mock`, `ollama`, and `vllm` profiles select inference
behavior only; they do not gate the base services. Passing `--profile mock` is
harmless and starts the same stack.

`APPLYSMART_INTERNAL_HMAC_SECRET` and `APPLYSMART_SESSION_COOKIE_SECRET` are
required in production but optional outside production (`.env.example`), which is
why this development stack starts without them. Defaults are never used for
secrets: no secret value is baked into an image, command, log, or repository
file.

### Ports and networks

| Service | Host port | Networks |
|---|---|---|
| `web` | `127.0.0.1:3000` only (development) | `edge`, `backend` |
| `ai` | none | `backend`, `inference` |
| `redis` | none | `backend` |
| `inference-ollama` / `inference-vllm` | none | `inference` |

`backend` and `inference` are internal Docker networks. No `network_mode: host`,
Docker socket mount, privileged mode, or public AI/Redis/metrics port exists.
Only `127.0.0.1:3000` is published; `ai`, `redis`, and inference publish no host
ports. `inference-ollama` and `inference-vllm` are profile stubs only: no local
image is available, no model is pulled, and they are not part of the default
stack or the `mock` profile. `inference-vllm` is not runnable until an image and
model are supplied (D-009). The `mock` provider is selected by the AI service
configuration, so it is active in the always-on base stack.

### Redis evidence

Redis requires a **development-only placeholder password** defined in
`docker-compose.yml` solely to exercise authentication in local Compose. It is
not a real credential and must never be reused or baked into an image.
Persistence is disabled (`--save ""`, `--appendonly no`), the memory cap is
128 MB with `allkeys-lru`, and no volume or backup path is mounted. The
healthcheck uses `REDISCLI_AUTH` so the password is not exposed in process
listings or logs. Redis runs as the image's non-root `redis` user (`user: redis`,
uid/gid 999) with a read-only root filesystem; writable `tmpfs` mounts are
declared at `/data` and `/tmp`. Verify with `CONFIG GET save`,
`CONFIG GET appendonly`, `CONFIG GET maxmemory`, `id -u`/`id -un`, and an
unauthenticated `PING` (must be rejected).

### Hardening

All three services run as their image's non-root user: web uid 1000, AI uid
10001, and Redis `redis` (uid/gid 999). Each has `no-new-privileges`, a read-only
root filesystem, `tmpfs` writable paths (`/tmp` for all services, plus `/data`
for Redis), restart `unless-stopped`, and CPU/memory limits (web 1 CPU/512 MB,
AI 1 CPU/512 MB, Redis 0.5 CPU/192 MB). The inference stubs are not started in
the default stack.

### Troubleshooting

- Port 3000 in use: stop the other listener; never bind to `0.0.0.0`.
- Docker unavailable: the dev script fails with a clear message.
- Stale containers: `scripts/dev.ps1 down` removes mock containers and networks.
- No model is available: the mock provider is the default and needs no inference
  service.
- Mode B fails at AI startup: `APPLYSMART_AI_INFERENCE_MODEL` must name a model
  already present in native Ollama. `scripts/dev.ps1 native` refuses to start
  when it is unset and never pulls one.
- `scripts/dev.ps1 down` removes base containers/networks; the override-only
  network is removed with
  `docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml down --remove-orphans`.

## Native Ollama host bridge (Mode B, T-014A / D-040)

Mode B lets the containerized AI service and the in-container evaluation runner
call the **owner's native Windows Ollama** at `host.docker.internal:11434`.
Mock remains the default; Mode A behaviour is unchanged.

```powershell
# Owner-side prerequisites (done once, outside this repository's tooling):
#   setx OLLAMA_HOST "0.0.0.0:11434"      # then restart the Ollama service/tray app
#   Restrict inbound TCP 11434 in Windows Firewall to the Docker Desktop/WSL
#   adapter subnet. Do not open the port to the LAN. No firewall command is
#   issued by this repository's scripts or tests.
$env:APPLYSMART_AI_INFERENCE_MODEL = 'qwen3:8b'   # an already-present local model
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/dev.ps1 native
# Equivalent direct command:
# docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml up -d
docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml run --rm ai `
  python -c "import urllib.request; print(urllib.request.urlopen('http://host.docker.internal:11434/api/version', timeout=5).status)"
```

The override adds `extra_hosts: host.docker.internal:host-gateway` and attaches
**only `ai`** (later `worker`) to a non-internal `bridge` network named
`applysmart-host-inference`. `web` and `redis` stay on their base networks, no
inference container starts, no model is pulled or deleted, no volume is added,
and no host port is published. The model name is never hardcoded: it comes from
`APPLYSMART_AI_INFERENCE_MODEL`. Missing model is reported by `health()` as
`model_present=False`; it is never a reason to pull. `unload_model()` uses
`keep_alive: 0` only and never deletes a model. Endpoint validation accepts
only `http(s)` URLs without userinfo/query/fragment whose host is one of
`host.docker.internal`, `127.0.0.1`, `localhost`, or `inference`.

Mode C (`--profile ollama`) remains available but is not started by Mode A or B.
Without the override, `host.docker.internal` does **not** resolve from `ai` on
the internal networks (verified: name-resolution failure), so the non-internal
bridge is required.

### Mode A/B config assertions (rerunnable)

```powershell
$ErrorActionPreference = 'Stop'
$failed = 0
function Check([string]$name, [bool]$ok) {
    Write-Host ((('{0}: {1}' -f $(if ($ok) { 'PASS' } else { 'FAIL' }), $name)))
    if (-not $ok) { $script:failed++ }
}
$a = docker compose config --format json | ConvertFrom-Json
$b = docker compose -f docker-compose.yml -f infrastructure/compose/native-ollama.override.yml config --format json | ConvertFrom-Json
$as = ($a.services.PSObject.Properties.Name | Sort-Object) -join ','
$bs = ($b.services.PSObject.Properties.Name | Sort-Object) -join ','
Check 'Mode A services are ai,redis,web' ($as -eq 'ai,redis,web')
Check 'Mode A has no host-inference network' (-not ($a.networks.PSObject.Properties.Name -contains 'host-inference'))
Check 'Mode A backends internal' ($a.networks.backend.internal -eq $true -and $a.networks.inference.internal -eq $true)
$aports = @(); foreach ($s in $a.services.PSObject.Properties) { foreach ($p in $s.Value.ports) { $aports += $p } }
$bports = @(); foreach ($s in $b.services.PSObject.Properties) { foreach ($p in $s.Value.ports) { $bports += $p } }
Check 'Mode A publishes only 127.0.0.1:3000' ($aports.Count -eq 1 -and $aports[0].host_ip -eq '127.0.0.1' -and $aports[0].published -eq '3000')
Check 'Mode B adds no published port' ($bports.Count -eq $aports.Count)
Check 'Mode B starts no inference container' ($bs -eq 'ai,redis,web')
$bai = ($b.services.ai.networks.PSObject.Properties.Name | Sort-Object) -join ','
Check 'Mode B ai has backend,inference,host-inference' ($bai -eq 'backend,host-inference,inference')
Check 'Mode B ai resolves host.docker.internal' ($b.services.ai.extra_hosts -contains 'host.docker.internal=host-gateway')
Check 'Mode B web excludes host-inference' (-not ($b.services.web.networks.PSObject.Properties.Name -contains 'host-inference'))
Check 'Mode B redis excludes host-inference' (-not ($b.services.redis.networks.PSObject.Properties.Name -contains 'host-inference'))
Check 'host-inference is a non-internal bridge' ($b.networks.'host-inference'.driver -eq 'bridge' -and -not $b.networks.'host-inference'.internal)
Check 'host-inference is project-named' ($b.networks.'host-inference'.name -eq 'applysmart-host-inference')
$aov = @(); $bov = @(); foreach ($n in @('ai','web','redis')) { $aov += @($a.services.$n.volumes).Count; $bov += @($b.services.$n.volumes).Count }
Check 'Mode B adds no volumes' (($aov -join ',') -eq ($bov -join ','))
if ($failed -gt 0) { exit 1 }
```
