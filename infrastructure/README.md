# infrastructure

Purpose: Docker Compose, proxy, and deployment hardening assets (T-005).

Ownership: Platform Coder.

This directory is intentionally empty in T-001. No Compose files, images, or secrets
exist yet.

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
