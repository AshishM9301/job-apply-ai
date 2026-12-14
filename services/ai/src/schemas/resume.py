"""Structured resume profile v1 (T-021).

Optional text is ``None`` (or absent), never an empty or placeholder string;
placeholder values are rejected by the model validators. Every string is
stripped and bounded, and every factual item can carry evidence IDs.

Maxima: ``raw`` 100, short fields (names, employers, degrees, URLs, ...) 500,
long fields (summary, bullets, project description) 2,000 characters.
"""

import re
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from schemas.base import ContractModel

MAX_RAW_DATE = 100
MAX_SHORT_TEXT = 500
MAX_LONG_TEXT = 2000

PLACEHOLDER_VALUES = frozenset({"", "n/a", "unknown", "not provided", "-", "none", "null"})


class ResumeModel(ContractModel):
    """Shared base: strips strings and rejects placeholders."""

    @model_validator(mode="before")
    @classmethod
    def _strip_strings(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {
                key: (value.strip() if isinstance(value, str) else value)
                for key, value in data.items()
            }
        return data

    @model_validator(mode="after")
    def _reject_placeholders(self) -> "ResumeModel":
        offenders = [
            name
            for name, value in self.__dict__.items()
            if isinstance(value, str) and value.lower() in PLACEHOLDER_VALUES
        ]
        if offenders:
            raise ValueError("placeholder value in field(s): " + ", ".join(sorted(offenders)))
        return self


def _unique_ids(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("evidence_ids must be unique")
    return values


class PartialDate(ResumeModel):
    """A date exactly as written plus optional parsed components."""

    raw: str = Field(min_length=1, max_length=MAX_RAW_DATE)
    year: int | None = Field(default=None, ge=1900, le=2100)
    month: int | None = Field(default=None, ge=1, le=12)
    day: int | None = Field(default=None, ge=1, le=31)

    @model_validator(mode="after")
    def _consistent_components(self) -> "PartialDate":
        if self.month is not None and self.year is None:
            raise ValueError("month requires year")
        if self.day is not None and self.month is None:
            raise ValueError("day requires month")
        if self.year is not None and not re.search(rf"(?<!\d){self.year}(?!\d)", self.raw):
            raise ValueError("year is not present in raw")
        return self


class DateRange(ResumeModel):
    start: PartialDate | None = None
    end: PartialDate | None = None
    is_current: bool = False

    @model_validator(mode="after")
    def _current_has_no_end(self) -> "DateRange":
        if self.is_current and self.end is not None:
            raise ValueError("is_current requires end to be None")
        return self


class ContactInfo(ResumeModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=MAX_SHORT_TEXT)
    email: str | None = Field(default=None, min_length=1, max_length=MAX_SHORT_TEXT)
    phone: str | None = Field(default=None, min_length=1, max_length=MAX_SHORT_TEXT)
    links: list[str] = Field(default_factory=list)


class ExperienceItem(ResumeModel):
    company: str = Field(min_length=1, max_length=MAX_SHORT_TEXT)
    title: str = Field(min_length=1, max_length=MAX_SHORT_TEXT)
    location: str | None = Field(default=None, min_length=1, max_length=MAX_SHORT_TEXT)
    dates: DateRange = Field(default_factory=DateRange)
    bullets: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("bullets")
    @classmethod
    def _bounded_bullets(cls, values: list[str]) -> list[str]:
        for value in values:
            if len(value) > MAX_LONG_TEXT:
                raise ValueError("bullet exceeds the maximum length")
        return values

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence(cls, values: list[str]) -> list[str]:
        return _unique_ids(values)


class EducationItem(ResumeModel):
    institution: str = Field(min_length=1, max_length=MAX_SHORT_TEXT)
    degree: str | None = Field(default=None, min_length=1, max_length=MAX_SHORT_TEXT)
    field_of_study: str | None = Field(default=None, min_length=1, max_length=MAX_SHORT_TEXT)
    dates: DateRange = Field(default_factory=DateRange)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence(cls, values: list[str]) -> list[str]:
        return _unique_ids(values)


class SkillItem(ResumeModel):
    name: str = Field(min_length=1, max_length=MAX_SHORT_TEXT)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence(cls, values: list[str]) -> list[str]:
        return _unique_ids(values)


class ProjectItem(ResumeModel):
    name: str = Field(min_length=1, max_length=MAX_SHORT_TEXT)
    description: str | None = Field(default=None, min_length=1, max_length=MAX_LONG_TEXT)
    url: str | None = Field(default=None, min_length=1, max_length=MAX_SHORT_TEXT)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence(cls, values: list[str]) -> list[str]:
        return _unique_ids(values)


class CertificationItem(ResumeModel):
    name: str = Field(min_length=1, max_length=MAX_SHORT_TEXT)
    issuer: str | None = Field(default=None, min_length=1, max_length=MAX_SHORT_TEXT)
    date: PartialDate | None = None
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("evidence_ids")
    @classmethod
    def _unique_evidence(cls, values: list[str]) -> list[str]:
        return _unique_ids(values)


class ResumeProfile(ResumeModel):
    """Top-level resume envelope; wire name is ``schemaVersion``."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    contact: ContactInfo = Field(default_factory=ContactInfo)
    summary: str | None = Field(default=None, min_length=1, max_length=MAX_LONG_TEXT)
    experience: list[ExperienceItem] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    skills: list[SkillItem] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    certifications: list[CertificationItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
