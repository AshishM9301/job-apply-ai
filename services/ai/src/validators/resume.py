"""Deterministic resume-profile validation (T-021).

Results carry field paths, evidence IDs, and counts only - never resume text.
Evidence support reuses the T-019 normalization; this module composes with
``EvidenceItem`` rather than re-implementing the ledger validator.

Documented metric regex (``METRIC_PATTERN``): percentages (``50%``), currency
(``$10,000``), multipliers (``3x``), grouped counts (``1,000``), and open-ended
counts (``10+``). Bare years (1900-2100) and ordinary list numbers do not match.
"""

import re
from collections.abc import Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field

from schemas.evidence import EvidenceItem
from schemas.resume import (
    PLACEHOLDER_VALUES,
    CertificationItem,
    DateRange,
    EducationItem,
    ExperienceItem,
    PartialDate,
    ProjectItem,
    ResumeProfile,
    SkillItem,
)
from validators.claims import normalize_for_matching

METRIC_PATTERN = re.compile(
    r"(?<![\w.])("
    r"\d+(?:[.,]\d+)*\s*%"
    r"|\$\s?\d[\d,.]*"
    r"|\d+(?:\.\d+)?\s*x"
    r"|\d+(?:[.,]\d{3})+(?![\w.])"
    r"|\d+\+"
    r")(?![\w])",
    re.IGNORECASE,
)


def find_metrics(text: str) -> list[str]:
    """Return metric-like substrings (documented pattern)."""
    return [match.group(1) for match in METRIC_PATTERN.finditer(text)]


def _light_normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


class ResumeValidation(BaseModel):
    """Outcome of validating one resume profile. Paths and IDs only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: bool
    missing_evidence_paths: list[str] = Field(default_factory=list)
    dangling_evidence_ids: list[str] = Field(default_factory=list)
    unsupported_date_paths: list[str] = Field(default_factory=list)
    unsupported_fact_paths: list[str] = Field(default_factory=list)
    invented_metric_paths: list[str] = Field(default_factory=list)
    empty_or_placeholder_paths: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _facts(profile: ResumeProfile) -> Iterable[tuple[str, str | None, list[str]]]:
    for index, experience in enumerate(profile.experience):
        yield (f"experience.{index}.company", experience.company, experience.evidence_ids)
        yield (f"experience.{index}.title", experience.title, experience.evidence_ids)
        for label, entry in (("start", experience.dates.start), ("end", experience.dates.end)):
            if entry is not None:
                yield (f"experience.{index}.dates.{label}", entry.raw, experience.evidence_ids)
    for index, education in enumerate(profile.education):
        yield (f"education.{index}.institution", education.institution, education.evidence_ids)
        if education.degree is not None:
            yield (f"education.{index}.degree", education.degree, education.evidence_ids)
        for label, entry in (("start", education.dates.start), ("end", education.dates.end)):
            if entry is not None:
                yield (f"education.{index}.dates.{label}", entry.raw, education.evidence_ids)
    for index, certification in enumerate(profile.certifications):
        yield (f"certifications.{index}.name", certification.name, certification.evidence_ids)
        if certification.date is not None:
            yield (
                f"certifications.{index}.date",
                certification.date.raw,
                certification.evidence_ids,
            )


def _dates(profile: ResumeProfile) -> Iterable[tuple[str, PartialDate]]:
    for index, experience in enumerate(profile.experience):
        for label, entry in (("start", experience.dates.start), ("end", experience.dates.end)):
            if entry is not None:
                yield (f"experience.{index}.dates.{label}", entry)
    for index, education in enumerate(profile.education):
        for label, entry in (("start", education.dates.start), ("end", education.dates.end)):
            if entry is not None:
                yield (f"education.{index}.dates.{label}", entry)
    for index, certification in enumerate(profile.certifications):
        if certification.date is not None:
            yield (f"certifications.{index}.date", certification.date)


def _range_years(dates: DateRange) -> tuple[int | None, int | None]:
    start = dates.start.year if dates.start is not None else None
    end = dates.end.year if dates.end is not None else None
    return (start, end)


def validate_resume(
    profile: ResumeProfile,
    evidence: Mapping[str, EvidenceItem],
    sources: Mapping[str, str],
) -> ResumeValidation:
    """Validate facts, dates, metrics, and evidence references of a profile."""
    missing: list[str] = []
    dangling: list[str] = []
    unsupported_date: list[str] = []
    unsupported_fact: list[str] = []
    invented_metric: list[str] = []
    placeholders: list[str] = []
    warnings: list[str] = []

    items: list[
        ExperienceItem | EducationItem | SkillItem | ProjectItem | CertificationItem
    ] = [
        *profile.experience,
        *profile.education,
        *profile.skills,
        *profile.projects,
        *profile.certifications,
    ]
    for item in items:
        for evidence_id in item.evidence_ids:
            if evidence_id not in evidence and evidence_id not in dangling:
                dangling.append(evidence_id)

    def grounded(item: EvidenceItem) -> bool:
        source = sources.get(item.source_id)
        if source is None:
            return True  # no source supplied: grounding is the ledger validator's rule
        return normalize_for_matching(item.text) in normalize_for_matching(source)

    def cited_texts(evidence_ids: list[str]) -> list[str]:
        return [
            evidence[evidence_id].text
            for evidence_id in evidence_ids
            if evidence_id in evidence and grounded(evidence[evidence_id])
        ]

    def supported(value: str, evidence_ids: list[str]) -> bool:
        needle = normalize_for_matching(value)
        return any(needle in normalize_for_matching(text) for text in cited_texts(evidence_ids))

    for path, value, evidence_ids in _facts(profile):
        if value is None:
            continue
        if not evidence_ids:
            missing.append(path)
            continue
        if not supported(value, evidence_ids):
            if path.endswith((".start", ".end", ".date")):
                unsupported_date.append(path)
            else:
                unsupported_fact.append(path)

    for path, entry in _dates(profile):
        for component, component_value in (("month", entry.month), ("day", entry.day)):
            if component_value is not None and not re.search(
                rf"(?<!\d)0?{component_value}(?!\d)", entry.raw
            ):
                warnings.append(f"date component {component} not present in raw at {path}")

    all_texts = [
        text
        for item in items
        for text in cited_texts(item.evidence_ids)
    ]

    def metric_supported(metric: str, texts: list[str]) -> bool:
        needle = _light_normalize(metric)
        return any(needle in _light_normalize(text) for text in texts)

    if profile.summary is not None:
        for metric in find_metrics(profile.summary):
            if not metric_supported(metric, all_texts):
                invented_metric.append("summary")
                break
    for index, experience_item in enumerate(profile.experience):
        item_texts = cited_texts(experience_item.evidence_ids)
        for bullet_index, bullet in enumerate(experience_item.bullets):
            for metric in find_metrics(bullet):
                if not metric_supported(metric, item_texts):
                    invented_metric.append(f"experience.{index}.bullets.{bullet_index}")
                    break

    optional_strings: list[tuple[str, str | None]] = [
        ("contact.full_name", profile.contact.full_name),
        ("contact.email", profile.contact.email),
        ("contact.phone", profile.contact.phone),
        ("summary", profile.summary),
    ]
    for index, item in enumerate(profile.experience):
        optional_strings.append((f"experience.{index}.location", item.location))
    for index, item in enumerate(profile.education):
        optional_strings.append((f"education.{index}.degree", item.degree))
        optional_strings.append((f"education.{index}.field_of_study", item.field_of_study))
    for index, item in enumerate(profile.projects):
        optional_strings.append((f"projects.{index}.description", item.description))
    for index, item in enumerate(profile.certifications):
        optional_strings.append((f"certifications.{index}.issuer", item.issuer))
    for path, value in optional_strings:
        if value is not None and value.strip().lower() in PLACEHOLDER_VALUES:
            placeholders.append(path)

    years = [(index, *_range_years(item.dates)) for index, item in enumerate(profile.experience)]
    for left in range(len(years)):
        for right in range(left + 1, len(years)):
            left_index, left_start, left_end = years[left]
            right_index, right_start, right_end = years[right]
            if (
                left_start is None
                or left_end is None
                or right_start is None
                or right_end is None
            ):
                continue
            if left_start <= right_end and right_start <= left_end:
                warnings.append(f"experience ranges overlap: {left_index},{right_index}")

    seen_pairs: dict[tuple[str, str], int] = {}
    for index, item in enumerate(profile.experience):
        if item.dates.end is not None and item.dates.start is None:
            warnings.append(f"experience end without start: {index}")
        key = (item.company.casefold(), item.title.casefold())
        if key in seen_pairs:
            warnings.append(f"duplicate employer and title: {seen_pairs[key]},{index}")
        else:
            seen_pairs[key] = index
    for index, item in enumerate(profile.skills):
        if not item.evidence_ids:
            warnings.append(f"skill without evidence: {index}")
    for index, item in enumerate(profile.projects):
        if not item.evidence_ids:
            warnings.append(f"project without evidence: {index}")

    valid = not (
        missing
        or dangling
        or unsupported_date
        or unsupported_fact
        or invented_metric
        or placeholders
    )
    return ResumeValidation(
        valid=valid,
        missing_evidence_paths=missing,
        dangling_evidence_ids=dangling,
        unsupported_date_paths=unsupported_date,
        unsupported_fact_paths=unsupported_fact,
        invented_metric_paths=invented_metric,
        empty_or_placeholder_paths=placeholders,
        warnings=warnings,
    )
