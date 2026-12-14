"""Deterministic JD validation and requirement IDs (T-022).

Results carry requirement IDs, field paths, counts, and the alias-map version
only - never JD text. Contradictions and hedged classifications are warnings;
unsupported quotes, invented skills, unsupported fields, and duplicate IDs
make the JD invalid.
"""

import hashlib
import json
import unicodedata
from collections import Counter

from pydantic import Field

from schemas.base import ContractModel
from schemas.job_description import JobDescription, RequirementKind
from validators.claims import normalize_for_matching
from validators.skills import AliasMap, alias_in_text, normalize_text

_HEDGE_MARKERS = ("nice to have", "preferred", "plus", "bonus", "a plus")
_NOT_REQUIRED_MARKERS = ("not required",)
_MANDATORY_MARKERS = ("must", "required")


def normalize_quote_for_id(source_quote: str) -> str:
    """NFKC, casefold, whitespace collapse, trim; punctuation preserved."""
    return " ".join(unicodedata.normalize("NFKC", source_quote).casefold().split())


def requirement_id(kind: RequirementKind, source_quote: str) -> str:
    """``req_`` plus 16 hex of SHA-256 over ``{kind, normalizedQuote}``."""
    payload = json.dumps(
        {"kind": kind.value, "normalizedQuote": normalize_quote_for_id(source_quote)},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return "req_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class JdValidation(ContractModel):
    """Outcome of validating one job description. IDs and paths only."""

    valid: bool
    alias_map_version: str
    unsupported_quote_ids: list[str] = Field(default_factory=list)
    invented_skill_paths: list[str] = Field(default_factory=list)
    unsupported_field_paths: list[str] = Field(default_factory=list)
    duplicate_requirement_ids: list[str] = Field(default_factory=list)
    contradictory_requirement_ids: list[str] = Field(default_factory=list)
    ambiguous_requirement_ids: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _ambiguity_reasons(kind: RequirementKind, quote: str) -> list[str]:
    lowered = quote.lower()
    reasons: list[str] = []
    if kind is RequirementKind.MANDATORY:
        if any(marker in lowered for marker in _HEDGE_MARKERS):
            reasons.append("mandatory_quote_hedged")
        if any(marker in lowered for marker in _NOT_REQUIRED_MARKERS):
            reasons.append("mandatory_quote_not_required")
    if kind is RequirementKind.OPTIONAL and any(
        marker in lowered for marker in _MANDATORY_MARKERS
    ):
        reasons.append("optional_quote_mandatory")
    return reasons


def validate_job_description(
    jd: JobDescription,
    source_text: str,
    alias_map: AliasMap,
) -> JdValidation:
    """Check quotes, skills, fields, duplicates, contradictions, ambiguity."""
    normalized_source = normalize_for_matching(source_text)

    unsupported_quotes: list[str] = []
    invented_paths: list[str] = []
    unsupported_fields: list[str] = []
    ambiguous_ids: list[str] = []
    warnings: list[str] = []
    skill_kinds: dict[str, set[RequirementKind]] = {}
    skill_requirement_ids: dict[str, list[str]] = {}

    counts = Counter(requirement.id for requirement in jd.requirements)
    duplicate_ids = sorted(requirement_id for requirement_id, count in counts.items() if count > 1)

    for index, requirement in enumerate(jd.requirements):
        if normalize_for_matching(requirement.source_quote) not in normalized_source:
            unsupported_quotes.append(requirement.id)

        normalized_quote = normalize_text(requirement.source_quote)
        for skill in requirement.skills:
            canonical = alias_map.canonical_for(skill.matched_alias)
            if canonical != skill.canonical or not alias_in_text(
                skill.matched_alias, normalized_quote
            ):
                invented_paths.append(f"requirements.{index}.skills.{skill.canonical}")
            skill_kinds.setdefault(skill.canonical, set()).add(requirement.kind)
            skill_requirement_ids.setdefault(skill.canonical, []).append(requirement.id)

        reasons = _ambiguity_reasons(requirement.kind, requirement.source_quote)
        if reasons:
            ambiguous_ids.append(requirement.id)
            warnings.extend(f"{requirement.id}: {reason}" for reason in reasons)

    for field_name, value in (("role_title", jd.role_title), ("company", jd.company)):
        if value is not None and normalize_for_matching(value) not in normalized_source:
            unsupported_fields.append(field_name)

    contradictory: list[str] = []
    for _canonical, kinds in sorted(skill_kinds.items()):
        if RequirementKind.MANDATORY in kinds and RequirementKind.OPTIONAL in kinds:
            for requirement_id in sorted(set(skill_requirement_ids.get(_canonical, []))):
                if requirement_id not in contradictory:
                    contradictory.append(requirement_id)
    if contradictory:
        warnings.append("same skill classified mandatory and optional")

    valid = not (
        unsupported_quotes or invented_paths or unsupported_fields or duplicate_ids
    )
    return JdValidation(
        valid=valid,
        alias_map_version=alias_map.version,
        unsupported_quote_ids=unsupported_quotes,
        invented_skill_paths=invented_paths,
        unsupported_field_paths=unsupported_fields,
        duplicate_requirement_ids=duplicate_ids,
        contradictory_requirement_ids=contradictory,
        ambiguous_requirement_ids=ambiguous_ids,
        warnings=warnings,
    )
