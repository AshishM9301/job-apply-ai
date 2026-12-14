"""JD models, requirement IDs, and deterministic validation (T-022 / T-022A)."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from schemas.job_description import (
    JdRequirement,
    JobDescription,
    NormalizedSkill,
    RequirementKind,
)
from validators.job_description import requirement_id, validate_job_description
from validators.skills import load_alias_map

CONTRACTS = Path(__file__).parent / "fixtures" / "contracts"
JD_FIXTURES = Path(__file__).parent / "fixtures" / "jd"
SENTINEL = "CANARY_JD_TEXT_SENTINEL"


def _load_contract(kind: str, name: str) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads((CONTRACTS / kind / name).read_text(encoding="utf-8"))
    return payload


def _load_jd(name: str) -> tuple[str, JobDescription]:
    payload: dict[str, Any] = json.loads((JD_FIXTURES / name).read_text(encoding="utf-8"))
    requirements = []
    for item in payload["requirements"]:
        quote = item["quote"]
        skills = []
        for alias_name in item["skills"]:
            canonical_name = load_alias_map().canonical_for(alias_name)
            if canonical_name is not None:
                skills.append(
                    NormalizedSkill(canonical=canonical_name, matchedAlias=alias_name)
                )
        requirements.append(
            JdRequirement(
                id=item.get("forceId") or requirement_id(RequirementKind(item["kind"]), quote),
                kind=RequirementKind(item["kind"]),
                sourceQuote=quote,
                skills=skills,
                ambiguous=item["ambiguous"],
            )
        )
    jd = JobDescription(
        roleTitle=payload["roleTitle"],
        company=payload["company"],
        requirements=requirements,
    )
    return payload["source"], jd


def _validate(name: str):
    source, jd = _load_jd(name)
    return validate_job_description(jd, source, load_alias_map())


def test_valid_contract_fixture_round_trips() -> None:
    jd = JobDescription.model_validate(_load_contract("valid", "JobDescription.valid.json"))
    restored = JobDescription.model_validate_json(jd.model_dump_json())
    assert restored == jd
    assert {item.kind for item in jd.requirements} == {
        RequirementKind.MANDATORY,
        RequirementKind.OPTIONAL,
    }


def test_unknown_field_and_bad_kind_are_rejected() -> None:
    with pytest.raises(ValidationError):
        JobDescription.model_validate(
            _load_contract("invalid", "JobDescription.unknown_field.json")
        )
    with pytest.raises(ValidationError):
        JobDescription.model_validate(_load_contract("invalid", "JobDescription.bad_kind.json"))


def test_optional_placeholders_and_duplicate_skills_are_rejected() -> None:
    with pytest.raises(ValidationError):
        JobDescription(roleTitle="N/A")
    with pytest.raises(ValidationError, match="unique by canonical"):
        JdRequirement(
            id="req_0123456789abcdef",
            kind=RequirementKind.MANDATORY,
            sourceQuote="Python required.",
            skills=[
                NormalizedSkill(canonical="python", matchedAlias="python"),
                NormalizedSkill(canonical="python", matchedAlias="python3"),
            ],
        )


def test_stable_requirement_ids() -> None:
    first = requirement_id(RequirementKind.MANDATORY, "Python required.")
    assert first == requirement_id(RequirementKind.MANDATORY, "Python required.")
    assert first != requirement_id(RequirementKind.OPTIONAL, "Python required.")
    assert first != requirement_id(RequirementKind.MANDATORY, "Python preferred.")


def test_valid_jd_passes() -> None:
    result = _validate("valid.json")
    assert result.valid is True, result
    assert result.alias_map_version == "1.0.0"


def test_contradictory_skill_is_flagged_not_invalid() -> None:
    result = _validate("contradictory.json")
    assert result.valid is True
    assert result.contradictory_requirement_ids


def test_invented_skill_is_flagged() -> None:
    result = _validate("invented_skill.json")
    assert result.valid is False
    assert result.invented_skill_paths


def test_unsupported_quote_and_field_are_flagged() -> None:
    result = _validate("unsupported.json")
    assert result.valid is False
    assert result.unsupported_quote_ids
    assert "company" in result.unsupported_field_paths


def test_ambiguity_heuristics() -> None:
    result = _validate("ambiguous.json")
    assert result.valid is True
    assert result.ambiguous_requirement_ids
    assert any("hedged" in warning for warning in result.warnings)
    assert any("optional_quote_mandatory" in warning for warning in result.warnings)


def test_duplicate_requirement_ids_fail() -> None:
    result = _validate("duplicate.json")
    assert result.valid is False
    assert result.duplicate_requirement_ids == ["req_1111111111111111"]


def test_sentinel_never_appears_in_results_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    source = "Engineer at Example Corp"
    jd = JobDescription(
        roleTitle=SENTINEL,
        requirements=[
            JdRequirement(
                id="req_0123456789abcdef",
                kind=RequirementKind.MANDATORY,
                sourceQuote=SENTINEL,
            )
        ],
    )
    result = validate_job_description(jd, source, load_alias_map())
    assert SENTINEL not in result.model_dump_json()
    assert SENTINEL not in caplog.text
    assert "role_title" in result.unsupported_field_paths
    assert result.unsupported_quote_ids == ["req_0123456789abcdef"]
