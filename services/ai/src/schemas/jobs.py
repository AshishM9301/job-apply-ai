"""Job envelopes shared by the web app and the AI service."""

from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, Field

from schemas.base import ContractModel
from schemas.errors import ErrorBody


class JobState(StrEnum):
    """Job lifecycle states (``ARCHITECTURE.md`` §7.3)."""

    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class JobStatus(ContractModel):
    """Coarse progress for one job; never contains prompts or model state."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    job_id: str = Field(min_length=1)
    tool: str = Field(min_length=1)
    state: JobState
    progress: int = Field(ge=0, le=100)
    phase: str | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    expires_at: AwareDatetime | None = None
    error: ErrorBody | None = None
    warnings: list[str] = Field(default_factory=list)


class JobCreated(ContractModel):
    """Minimal acknowledgement returned when a job is accepted."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    job_id: str = Field(min_length=1)
    state: JobState
    created_at: AwareDatetime
