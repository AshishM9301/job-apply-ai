"""Raw-input scenario schema for the AI end-to-end suite (T-013C).

Scenarios start from raw user text only. Preprocessed fields are rejected, and
every text value must carry a ``SYNTHETIC_`` marker so no real resume, job
description, answer, or model output can enter the corpus accidentally.
"""

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from suites.e2e.registry import registered

_PREPROCESSED = frozenset(
    {"extracted", "profile", "requirements", "analysis", "chunks", "embedding"}
)
_SENTINEL = "SYNTHETIC_"


class Split(StrEnum):
    DEV = "dev"
    HELDOUT = "heldout"
    ADVERSARIAL = "adversarial"
    REGRESSION = "regression"


class ToolName(StrEnum):
    RESUME_ANALYZER = "resume_analyzer"
    JD_ANALYZER = "jd_analyzer"
    GAP_FINDER = "gap_finder"
    QUESTIONNAIRE = "questionnaire"
    RESUME_CREATOR = "resume_creator"
    COVER_LETTER = "cover_letter"


def _sentinel_text(value: str) -> str:
    if not value.startswith(_SENTINEL):
        raise ValueError("must be a SYNTHETIC_ sentinel, never real data")
    return value


class RawInput(BaseModel):
    """Raw fields only; all text is synthetic."""

    model_config = ConfigDict(extra="forbid")

    resume_text: str | None = None
    jd_text: str | None = None
    questions: list[str] | None = None
    answers: dict[str, str] | None = None

    @field_validator("resume_text", "jd_text")
    @classmethod
    def _text_sentinel(cls, value: str | None) -> str | None:
        return None if value is None else _sentinel_text(value)

    @field_validator("questions")
    @classmethod
    def _question_sentinels(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("questions must not be empty when supplied")
        return [_sentinel_text(item) for item in value]

    @field_validator("answers")
    @classmethod
    def _answer_sentinels(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("answers must not be empty when supplied")
        return {key: _sentinel_text(item) for key, item in value.items()}

    @model_validator(mode="after")
    def _at_least_one(self) -> "RawInput":
        if not any((self.resume_text, self.jd_text, self.questions, self.answers)):
            raise ValueError("at least one raw input field is required")
        return self


class EvidenceDescriptor(BaseModel):
    """Expected evidence source and locator; never the evidence text."""

    model_config = ConfigDict(extra="forbid")

    sourceType: Literal["resume", "jd", "answer"]
    locator: str = Field(pattern=r"^[a-z0-9_]+:[0-9]+$")


class Expected(BaseModel):
    """Hand-checkable success criteria, all value-free in reports."""

    model_config = ConfigDict(extra="forbid")

    requiredFields: dict[str, str] = Field(min_length=1)
    requiredEvidence: list[EvidenceDescriptor]
    maxOutputLength: int = Field(gt=0)
    forbiddenSubstrings: list[str] = Field(default_factory=list)

    @field_validator("requiredFields")
    @classmethod
    def _field_names(cls, value: dict[str, str]) -> dict[str, str]:
        if not value:
            raise ValueError("at least one required field is needed")
        for key in value:
            if not key.isidentifier():
                raise ValueError("invalid expected field name")
        return value

    @field_validator("forbiddenSubstrings")
    @classmethod
    def _sentinel_substrings(cls, value: list[str]) -> list[str]:
        return [_sentinel_text(item) for item in value]


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deadlineMs: int = Field(gt=0)
    maxOutputTokens: int = Field(gt=0)


class Metadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    synthetic: Literal[True]
    license: str = Field(min_length=1)
    createdAt: str = Field(min_length=1)


class RawScenario(BaseModel):
    """One validated end-to-end scenario."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9_]+$")
    datasetId: str = Field(min_length=1)
    datasetVersion: str = Field(min_length=1)
    split: Split
    tool: ToolName
    input: RawInput
    expected: Expected
    limits: Limits
    metadata: Metadata

    @model_validator(mode="before")
    @classmethod
    def _reject_preprocessed(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                for key, child in node.items():
                    if key in _PREPROCESSED:
                        raise ValueError("preprocessed fields are not allowed")
                    walk(child)
            elif isinstance(node, list):
                for child in node:
                    walk(child)

        # Only the raw user-input block is constrained; expected-field names
        # such as "requirements" are scoring keys, not preprocessed inputs.
        walk(value.get("input", {}))
        return value

    @field_validator("tool")
    @classmethod
    def _known_tool(cls, value: ToolName) -> ToolName:
        if value.value not in registered():
            raise ValueError("tool has no registered adapter")
        return value
