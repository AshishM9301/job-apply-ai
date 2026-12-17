"""T-024 worker runtime entrypoint configuration tests."""

import pytest

from config.settings import Settings
from workers.runner import WorkerConfigurationError, build_worker


def test_worker_requires_redis_url() -> None:
    settings = Settings(APPLYSMART_APP_ENV="development")
    with pytest.raises(WorkerConfigurationError) as raised:
        build_worker(settings)
    assert str(raised.value) == "APPLYSMART_REDIS_URL is required for the worker."


def test_worker_builds_from_validated_settings() -> None:
    settings = Settings(
        APPLYSMART_APP_ENV="development",
        APPLYSMART_REDIS_URL="redis://127.0.0.1:6379/0",
        APPLYSMART_AI_JOB_LEASE_SECONDS="45s",
        APPLYSMART_AI_JOB_DEADLINE="120s",
    )
    worker, store = build_worker(settings)
    assert worker.config.lease_seconds == 45
    assert worker.config.deadline_seconds == 120
    assert worker.concurrency == 1
    assert worker.config.poll_wait_ms == 100
    assert store is not None
