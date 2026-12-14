"""Job description contract v1 (T-022).

Requirement IDs are ``req_`` plus 16 hex characters of SHA-256 over canonical
JSON ``{kind, normalizedQuote}`` (see ``validators.job_description``). Quotes are
verbatim JD text and bounded; optional fields are ``None`` or absent, never
empty or placeholder strings.
"""

from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator

from schemas.base import ContractModel

MAX_QUOTE = 2000
MAX_TITLE = 300
MAX_SKILL = 100

_PLACEHOLDER_VALUES = frozenset({"", "n/a", "unknown", "not provided", "-", "none", "null"})


class RequirementKind(StrEnum):
    """How a requirement item was classified."""

    MANDATORY = "mandatory"
    OPTIONAL = "optional"
    RESPONSIBILITY = "responsibility"
    QUALIFICATION = "qualification"


class NormalizedSkill(ContractModel):
    """A canonical skill plus the alias that matched in the source text."""

    canonical: str = Field(min_length=1, max_length=MAX_SKILL)
    matched_alias: str = Field(min_length=1, max_length=MAX_SKILL)

    @field_validator("canonical", "matched_alias")
    @classmethod
    def _lowercase(cls, value: str) -> str:
        if value != value.lower().strip():
            raise ValueError("must be lowercase and stripped")
        return value


class JdRequirement(ContractModel):
    """One JD requirement item with its verbatim quote and normalized skills."""

    id: str = Field(pattern=r"^req_[0-9a-f]{16}$")
    kind: RequirementKind
    source_quote: str = Field(min_length=1, max_length=MAX_QUOTE)
    skills: list[NormalizedSkill] = Field(default_factory=list)
    ambiguous: bool = False
    ambiguity_reasons: list[str] = Field(default_factory=list)

    @field_validator("source_quote")
    @classmethod
    def _non_blank_quote(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source_quote must not be blank")
        return value

    @field_validator("skills")
    @classmethod
    def _unique_canonical(cls, values: list[NormalizedSkill]) -> list[NormalizedSkill]:
        canonical = [skill.canonical for skill in values]
        if len(set(canonical)) != len(canonical):
            raise ValueError("skills must be unique by canonical name")
        return values


class JobDescription(ContractModel):
    """Top-level JD envelope; wire name is ``schemaVersion``."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    role_title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    company: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    requirements: list[JdRequirement] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("role_title", "company")
    @classmethod
    def _optional_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if stripped.lower() in _PLACEHOLDER_VALUES:
            raise ValueError("placeholder values are not allowed")
        return stripped
