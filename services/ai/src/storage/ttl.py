"""Retention defaults and hard caps (PRIVACY.md §6.2, T-011).

| Key family | Default | Hard maximum |
|---|---|---|
| `job:input:{jobId}` | deleted at terminal | 1800 s from creation |
| `job:{jobId}` / `job:result:{jobId}` | 1800 s from terminal | 1800 s |
| `session_jobs:{binding}` | session lifetime | 24 h |
| `idem:{binding}:{hash}` | 600 s | 600 s |
| `stream:jobs:dead` | 24 h | 24 h |

Every write requires an explicit positive TTL; there is no untimed write path.
"""

from storage.errors import InvalidTTLError

INPUT_HARD_CAP_SECONDS = 1800
RESULT_HARD_CAP_SECONDS = 1800
SESSION_JOBS_TTL_SECONDS = 24 * 3600
IDEMPOTENCY_TTL_SECONDS = 600
DEAD_STREAM_TTL_SECONDS = 24 * 3600

# Grace for an input key whose job metadata has not been written yet. Tied to
# the queue visibility/lease window: a fresh input must not be swept while a
# concurrent worker is about to claim it.
INPUT_SWEEP_GRACE_SECONDS = 60

SWEEP_MAX_KEYS = 500
SWEEP_MAX_ITERATIONS = 50
PURGE_MAX_KEYS = 500
PURGE_MAX_ITERATIONS = 50


def require_positive_ttl(ttl_seconds: int) -> int:
    """Reject zero, negative, non-integer, and over-long TTLs."""
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int):
        raise InvalidTTLError()
    if ttl_seconds <= 0 or ttl_seconds > SESSION_JOBS_TTL_SECONDS:
        raise InvalidTTLError()
    return ttl_seconds


def result_ttl(configured_retention: int) -> int:
    """Clamp the configured result retention to the 30-minute hard cap."""
    if (
        isinstance(configured_retention, bool)
        or not isinstance(configured_retention, int)
        or configured_retention <= 0
    ):
        raise InvalidTTLError()
    return min(configured_retention, RESULT_HARD_CAP_SECONDS)


def input_ttl(created_at: int, now: int) -> int:
    """Remaining input lifetime, never more than 30 minutes from creation."""
    remaining = INPUT_HARD_CAP_SECONDS - (now - created_at)
    return require_positive_ttl(min(remaining, INPUT_HARD_CAP_SECONDS))


def idempotency_ttl() -> int:
    return IDEMPOTENCY_TTL_SECONDS


def dead_stream_ttl() -> int:
    return DEAD_STREAM_TTL_SECONDS
