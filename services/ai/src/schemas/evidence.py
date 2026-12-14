"""Evidence and claim-ledger contract (T-019).

Evidence text is job-scoped user data: it is never logged, never placed in
metrics, and never embedded in error messages. IDs are one-way hashes and are
only meaningful within a job.
"""

from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator, model_validator

from schemas.base import ContractModel

MAX_EVIDENCE_TEXT = 4000
MAX_CLAIM_TEXT = 4000

_SOURCE_ID_PATTERN = r"^[A-Za-z0-9_-]{1,128}$"
_EVIDENCE_ID_PATTERN = r"^ev_[0-9a-f]{16}$"
_CLAIM_ID_PATTERN = r"^(clm_[0-9a-f]{16}|[A-Za-z0-9_-]{1,64})$"


class EvidenceSourceType(StrEnum):
    """Where an evidence item came from."""

    RESUME = "resume"
    JD = "jd"
    ANSWER = "answer"
    USER_CONFIRMED = "user_confirmed"


class ClaimKind(StrEnum):
    """What a claim asserts."""

    EXPERIENCE = "experience"
    SKILL = "skill"
    EDUCATION = "education"
    ACHIEVEMENT = "achievement"
    SUMMARY = "summary"
    OTHER = "other"


class ClaimStatus(StrEnum):
    """Lifecycle of a claim. Only ``supported`` is document-extracted."""

    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    USER_CONFIRMED = "user_confirmed"
    UNKNOWN = "unknown"


class SourceLocator(ContractModel):
    """Optional position inside the original source document."""

    page: int | None = Field(default=None, ge=1)
    line_start: int | None = Field(default=None, ge=0)
    line_end: int | None = Field(default=None, ge=0)
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _ordered_pairs(self) -> "SourceLocator":
        if (
            self.line_start is not None
            and self.line_end is not None
            and self.line_end < self.line_start
        ):
            raise ValueError("line_end must be greater than or equal to line_start")
        if (
            self.char_start is not None
            and self.char_end is not None
            and self.char_end < self.char_start
        ):
            raise ValueError("char_end must be greater than or equal to char_start")
        return self

    @property
    def has_pair(self) -> bool:
        return (
            self.line_start is not None and self.line_end is not None
        ) or (self.char_start is not None and self.char_end is not None)


class EvidenceItem(ContractModel):
    """One quoted piece of evidence with its provenance."""

    id: str = Field(pattern=_EVIDENCE_ID_PATTERN)
    source_type: EvidenceSourceType
    source_id: str = Field(pattern=_SOURCE_ID_PATTERN)
    locator: SourceLocator | None = None
    text: str = Field(min_length=1, max_length=MAX_EVIDENCE_TEXT)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        if value != value.strip():
            raise ValueError("text must be stripped")
        return value

    @model_validator(mode="after")
    def _document_locator(self) -> "EvidenceItem":
        if self.source_type is EvidenceSourceType.USER_CONFIRMED:
            return self
        if self.locator is None or not self.locator.has_pair:
            raise ValueError("document evidence requires a locator pair")
        return self


class Claim(ContractModel):
    """One generated or extracted assertion and the evidence behind it."""

    id: str = Field(pattern=_CLAIM_ID_PATTERN)
    text: str = Field(min_length=1, max_length=MAX_CLAIM_TEXT)
    kind: ClaimKind
    status: ClaimStatus
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("text")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        if value != value.strip():
            raise ValueError("text must be stripped")
        return value

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence_ids(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("evidence_ids must be unique within a claim")
        return values


class ClaimLedger(ContractModel):
    """Versioned envelope for claims and their evidence."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    claims: list[Claim] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_claim_ids(self) -> "ClaimLedger":
        ids = [claim.id for claim in self.claims]
        if len(set(ids)) != len(ids):
            raise ValueError("Claim.id values must be unique within a ledger")
        return self
