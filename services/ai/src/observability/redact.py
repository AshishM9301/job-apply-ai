"""Value-shape validators and URL sanitizers; never echoes rejected values."""

import os
import re
from typing import Any
from urllib.parse import urlsplit

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
JOB_ID_RE = re.compile(r"^job_[A-Za-z0-9_-]{16,54}$")
LOWER_SNAKE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ERROR_CODE_RE = re.compile(r"^E_[A-Z_]+$")

LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR"})
EVENT_NAMES = frozenset(
    {"config.loaded", "config.invalid", "trpc.error", "http.request"}
)
STATUSES = frozenset(
    {
        "ok",
        "error",
        "development",
        "test",
        "production",
        "ready",
        "not_ready",
        "2xx",
        "3xx",
        "4xx",
        "5xx",
    }
)
COUNT_KEYS = frozenset(
    {
        "missingProductionRequired",
        "sessionIdleTtl",
        "sessionAbsoluteTtl",
        "resultRetention",
        "rateLimitSessionDaily",
        "droppedFields",
        "requests",
        "errors",
        "inferenceTimeoutSeconds",
        "jobDeadlineSeconds",
        "inferenceMaxRetries",
        "inferenceRetryBackoffMs",
        "inferenceContextTokens",
        "inferenceMaxOutputTokens",
        "inferenceHealthTimeoutSeconds",
        "redisConfigured",
        "hmacConfigured",
    }
)
ALLOWED_FIELDS = frozenset(
    {
        "requestId",
        "jobId",
        "tool",
        "phase",
        "durationMs",
        "status",
        "errorCode",
        "counts",
    }
)


def sanitize_url(value: str) -> str | None:
    """Keep scheme, host, port, and path; drop userinfo, query, and fragment."""
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    netloc = parts.netloc.rsplit("@", 1)[-1]
    return f"{parts.scheme}://{netloc}{parts.path}"


def active_level() -> str:
    candidate = os.environ.get("APPLYSMART_LOG_LEVEL", "INFO")
    return candidate if candidate in LOG_LEVELS else "INFO"


def is_request_id(value: Any) -> bool:
    return isinstance(value, str) and REQUEST_ID_RE.fullmatch(value) is not None


def is_job_id(value: Any) -> bool:
    return isinstance(value, str) and JOB_ID_RE.fullmatch(value) is not None


def is_lower_snake(value: Any) -> bool:
    return isinstance(value, str) and LOWER_SNAKE_RE.fullmatch(value) is not None


def is_error_code(value: Any) -> bool:
    return isinstance(value, str) and ERROR_CODE_RE.fullmatch(value) is not None


def is_status(value: Any) -> bool:
    return isinstance(value, str) and value in STATUSES


def is_non_negative_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0
