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
- Web-only variables are web-owned names from the contract (e.g.
  `APPLYSMART_PUBLIC_ORIGIN`); AI-only variables use `APPLYSMART_AI_<NAME>`.
- Secrets are never given real defaults, are never logged, and are redacted
  (`[REDACTED]`) in startup summaries.
- Durations accept `90s`, `30m`, `12h`, `1d`, or plain seconds; zero, negative,
  malformed, and values above one year are rejected.
- Validation errors name variables only, never values.

The AI service reads this contract in `services/ai/src/config/settings.py` (T-004).
Web-side validation is planned for `apps/web/src/server/config/` and is pending.
Compose and deployment wiring arrive in T-005 and later tasks.
