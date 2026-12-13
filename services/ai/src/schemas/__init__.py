"""Cross-boundary contract schemas (Pydantic is the single source of truth)."""

from schemas.base import SCHEMA_VERSION, ContractModel
from schemas.errors import ErrorBody, ErrorCode, ErrorResponse
from schemas.jobs import JobCreated, JobState, JobStatus

__all__ = [
    "SCHEMA_VERSION",
    "ContractModel",
    "ErrorBody",
    "ErrorCode",
    "ErrorResponse",
    "JobCreated",
    "JobState",
    "JobStatus",
]
