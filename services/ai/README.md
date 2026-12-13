# services/ai

ApplySmart AI service: the FastAPI control plane for the ApplySmart monorepo.

- Runtime: Python 3.13 with FastAPI, Pydantic, and Pydantic Settings.
- Packaging: `pyproject.toml` + `uv.lock` (managed with uv).
- Routes (T-003): `GET /internal/v1/health` and `GET /ready` only.
- Tests: `pytest` (run inside the container; host Python is not used).
- Container: `docker build -f services/ai/Dockerfile services/ai`.

Owned by the AI Coder. No jobs, queue, worker, inference, model, or prompt code exists yet.
