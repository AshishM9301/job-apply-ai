"""Namespaced Redis key builders with strict identifier validation (T-011).

Only the six documented keys are produced. Every builder is total on valid
input and raises :class:`InvalidKeyError` (with a value-free message) on
anything else, so untrusted identifiers can never inject a namespace.
"""

import re

from storage.errors import InvalidKeyError

_JOB_ID_RE = re.compile(r"^job_[A-Za-z0-9_-]{16,54}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

DEAD_STREAM_KEY = "stream:jobs:dead"


def validate_job_id(job_id: str) -> str:
    """Accept only `job_` plus 16–54 URL-safe characters; never echo the input."""
    if not isinstance(job_id, str) or _JOB_ID_RE.fullmatch(job_id) is None:
        raise InvalidKeyError()
    return job_id


def validate_binding(binding: str) -> str:
    """Accept exactly 64 lowercase hex characters (HMAC-SHA256 hex)."""
    if not isinstance(binding, str) or _HEX64_RE.fullmatch(binding) is None:
        raise InvalidKeyError()
    return binding


def validate_hash(value: str) -> str:
    """Accept exactly 64 lowercase hex characters (SHA-256 hex)."""
    return validate_binding(value)


def job_key(job_id: str) -> str:
    return f"job:{validate_job_id(job_id)}"


def job_input_key(job_id: str) -> str:
    return f"job:input:{validate_job_id(job_id)}"


def job_result_key(job_id: str) -> str:
    return f"job:result:{validate_job_id(job_id)}"


def session_jobs_key(binding: str) -> str:
    return f"session_jobs:{validate_binding(binding)}"


def idempotency_key(binding: str, hash_value: str) -> str:
    return f"idem:{validate_binding(binding)}:{validate_hash(hash_value)}"


def job_id_from_key(key: str) -> str:
    """Recover a validated job ID from `job:{jobId}`; reject other namespaces."""
    prefix = "job:"
    if not key.startswith(prefix):
        raise InvalidKeyError()
    return validate_job_id(key[len(prefix) :])


def job_id_from_input_key(key: str) -> str:
    """Recover a validated job ID from `job:input:{jobId}`."""
    prefix = "job:input:"
    if not key.startswith(prefix):
        raise InvalidKeyError()
    return validate_job_id(key[len(prefix) :])
