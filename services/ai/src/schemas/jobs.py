"""Job envelopes shared by the web app and the AI service."""

from enum import StrEnum
from typing import Any, Literal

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


JobTool = Literal[
    "resume_analyzer",
    "jd_analyzer",
    "gap_finder",
    "questionnaire",
    "resume_creator",
    "cover_letter",
]
TOOL_ALLOWLIST = frozenset(
    {
        "resume_analyzer",
        "jd_analyzer",
        "gap_finder",
        "questionnaire",
        "resume_creator",
        "cover_letter",
    }
)
HEX64 = r"^[0-9a-f]{64}$"
JOB_ID = r"^job_[A-Za-z0-9_-]{16,54}$"
HANDLE = r"^hdl_[0-9a-f]{64}$"
IDEMPOTENCY = r"^[A-Za-z0-9_-]{8,128}$"


class JobSubmitRequest(ContractModel):
    """Internal signed submission body (D-046); carries only the staged handle and identity."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    handle: str = Field(pattern=HANDLE)
    session_binding: str = Field(pattern=HEX64)
    idempotency_key: str = Field(pattern=IDEMPOTENCY)
    digest: str = Field(pattern=HEX64)
    tool: JobTool


class JobLookupRequest(ContractModel):
    """Signed status/result body; ownership is bound to the one-way session ID."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    job_id: str = Field(pattern=JOB_ID)
    session_binding: str = Field(pattern=HEX64)


class JobCancelRequest(JobLookupRequest):
    """Explicit cancellation; no reason text is accepted or stored."""


class JobPurgeRequest(ContractModel):
    """Signed whole-session purge; no payload may accompany it."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    session_binding: str = Field(pattern=HEX64)


class JobPurgeResponse(ContractModel):
    """Safe purge outcome; partial means a bounded pass left state for retry."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["deleted", "partial"]
    retry_after: int | None = Field(default=None, ge=1)


class Usage(ContractModel):
    """Aggregate-only counters; no prompt text and no token values are guessed."""

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    llm_calls: int = Field(default=0, ge=0)
    retries: int = Field(default=0, ge=0)
    duration_ms: int = Field(default=0, ge=0)


class JobResult(ContractModel):
    """Terminal envelope from ARCHITECTURE section 6.4; deterministic synthetic result."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    job_id: str = Field(pattern=JOB_ID)
    tool: JobTool
    result: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
