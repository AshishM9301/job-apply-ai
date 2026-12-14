"""Resume profile models and deterministic validators (T-021)."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from schemas.evidence import EvidenceItem, EvidenceSourceType, SourceLocator
from schemas.resume import DateRange, PartialDate, ResumeProfile
from validators.evidence import build_evidence_item
from validators.resume import ResumeValidation, find_metrics, validate_resume

CONTRACT_FIXTURES = Path(__file__).parent / "fixtures" / "contracts"
RESUME_FIXTURES = Path(__file__).parent / "fixtures" / "resume"
SENTINEL = "CANARY_RESUME_TEXT_SENTINEL"


def _substitute(value: Any, lookup: dict[str, str]) -> Any:
    if isinstance(value, str):
        for token, replacement in lookup.items():
            value = value.replace(token, replacement)
        return value
    if isinstance(value, list):
        return [_substitute(item, lookup) for item in value]
    if isinstance(value, dict):
        return {key: _substitute(item, lookup) for key, item in value.items()}
    return value


def load_resume_fixture(
    name: str,
) -> tuple[dict[str, str], dict[str, EvidenceItem], ResumeProfile]:
    payload: dict[str, Any] = json.loads((RESUME_FIXTURES / name).read_text(encoding="utf-8"))
    evidence_items = [
        build_evidence_item(
            EvidenceSourceType(item["sourceType"]),
            item["sourceId"],
            SourceLocator(**item["locator"]),
            item["text"],
        )
        for item in payload["evidence"]
    ]
    lookup = {f"@evidence_{index}": item.id for index, item in enumerate(evidence_items)}
    profile = ResumeProfile.model_validate(_substitute(payload["profile"], lookup))
    return payload["sources"], {item.id: item for item in evidence_items}, profile


def _load_contract(kind: str, name: str) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(
        (CONTRACT_FIXTURES / kind / name).read_text(encoding="utf-8")
    )
    return payload


def test_valid_contract_fixture_round_trips() -> None:
    profile = ResumeProfile.model_validate(_load_contract("valid", "ResumeProfile.valid.json"))
    restored = ResumeProfile.model_validate_json(profile.model_dump_json())

    assert restored == profile
    assert profile.education[0].field_of_study is None  # unknown stays None
    assert profile.experience[0].dates.start is not None
    assert profile.experience[0].dates.start.raw == "2019-01"  # preserved exactly
    assert profile.contact.full_name == "Jordan Exampleton"


def test_null_optional_stays_none() -> None:
    profile = ResumeProfile.model_validate(
        {"contact": {}, "summary": None, "experience": []}
    )
    assert profile.summary is None


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ResumeProfile.model_validate(_load_contract("invalid", "ResumeProfile.unknown_field.json"))


def test_empty_optional_is_rejected() -> None:
    # The shared fixture is a schema-level violation (minLength 1) so both
    # Pydantic and Zod reject it.
    with pytest.raises(ValidationError):
        ResumeProfile.model_validate(_load_contract("invalid", "ResumeProfile.empty_optional.json"))
    # Placeholder rejection is a Python model rule (not expressible in JSON Schema).
    with pytest.raises(ValidationError, match="placeholder"):
        ResumeProfile.model_validate({"summary": "N/A"})


def test_bad_date_components_are_rejected() -> None:
    # The shared fixture is a schema-level violation (month out of range) so
    # both Pydantic and Zod reject it.
    with pytest.raises(ValidationError):
        ResumeProfile.model_validate(_load_contract("invalid", "ResumeProfile.bad_date.json"))
    # Raw/component consistency is a Python model rule (not expressible in JSON Schema).
    with pytest.raises(ValidationError, match="year is not present in raw"):
        PartialDate(raw="2019", year=2020)
    with pytest.raises(ValidationError, match="month requires year"):
        PartialDate(raw="2020", month=5)
    with pytest.raises(ValidationError, match="day requires month"):
        PartialDate(raw="2020", year=2020, day=5)
    with pytest.raises(ValidationError, match="is_current requires end"):
        DateRange(end=PartialDate(raw="2020", year=2020), is_current=True)


def test_metric_pattern_is_documented() -> None:
    assert "50%" in find_metrics("grew 50%")
    assert "$10,000" in find_metrics("saved $10,000")
    assert "3x" in find_metrics("sped up 3x")
    assert "1,000" in find_metrics("served 1,000 users")
    assert "10+" in find_metrics("10+ years")
    assert find_metrics("in 2020 for item 1") == []


def test_supported_profile_is_valid() -> None:
    sources, evidence, profile = load_resume_fixture("supported.json")
    result = validate_resume(profile, evidence, sources)
    assert result.valid is True, result


def test_fabricated_employer_is_flagged() -> None:
    sources, evidence, profile = load_resume_fixture("fabricated_employer.json")
    result = validate_resume(profile, evidence, sources)
    assert result.valid is False
    assert "experience.0.company" in result.unsupported_fact_paths


def test_invented_metric_is_flagged() -> None:
    sources, evidence, profile = load_resume_fixture("invented_metric.json")
    result = validate_resume(profile, evidence, sources)
    assert result.valid is False
    assert "experience.0.bullets.0" in result.invented_metric_paths


def test_dangling_evidence_is_flagged() -> None:
    sources, evidence, profile = load_resume_fixture("dangling_evidence.json")
    result = validate_resume(profile, evidence, sources)
    assert result.valid is False
    assert "ev_ffffffffffffffff" in result.dangling_evidence_ids


def test_missing_evidence_is_flagged() -> None:
    sources, evidence, profile = load_resume_fixture("missing_evidence.json")
    result = validate_resume(profile, evidence, sources)
    assert result.valid is False
    assert "experience.0.company" in result.missing_evidence_paths
    assert "experience.0.title" in result.missing_evidence_paths


def test_date_not_in_evidence_is_unsupported() -> None:
    sources, evidence, profile = load_resume_fixture("supported.json")
    item = profile.experience[0]
    mutated = profile.model_copy(
        update={
            "experience": [
                item.model_copy(
                    update={
                        "dates": DateRange(start=PartialDate(raw="2018", year=2018))
                    }
                )
            ]
        }
    )
    result = validate_resume(mutated, evidence, sources)
    assert "experience.0.dates.start" in result.unsupported_date_paths


def _evidence(text: str) -> EvidenceItem:
    locator = SourceLocator(page=1, line_start=1, line_end=1)
    return build_evidence_item(EvidenceSourceType.RESUME, "src_resume_0001", locator, text)


def test_sentinel_never_appears_in_results_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    item = _evidence("Example Corp")
    profile = ResumeProfile.model_validate(
        {
            "experience": [
                {
                    "company": SENTINEL,
                    "title": "Software Engineer",
                    "evidenceIds": [item.id],
                }
            ]
        }
    )
    result = validate_resume(profile, {item.id: item}, {"src_resume_0001": "Example Corp"})

    rendered = result.model_dump_json()
    assert SENTINEL not in rendered
    assert SENTINEL not in caplog.text
    assert "experience.0.company" in result.unsupported_fact_paths


def test_warnings_for_overlap_duplicates_and_missing_skill_evidence() -> None:
    item = _evidence("Example Corp")
    profile = ResumeProfile.model_validate(
        {
            "experience": [
                {
                    "company": "Example Corp",
                    "title": "Engineer",
                    "dates": {
                        "start": {"raw": "2018", "year": 2018},
                        "end": {"raw": "2021", "year": 2021},
                    },
                    "evidenceIds": [item.id],
                },
                {
                    "company": "Example Corp",
                    "title": "Engineer",
                    "dates": {
                        "start": {"raw": "2020", "year": 2020},
                        "end": {"raw": "2022", "year": 2022},
                    },
                    "evidenceIds": [item.id],
                },
            ],
            "skills": [{"name": "Python"}],
        }
    )
    result = validate_resume(profile, {item.id: item}, {})
    joined = "\n".join(result.warnings)
    assert "experience ranges overlap: 0,1" in joined
    assert "duplicate employer and title: 0,1" in joined
    assert "skill without evidence: 0" in joined


def test_date_component_absent_from_raw_is_a_warning() -> None:
    item = _evidence("Example Corp 2020")
    profile = ResumeProfile.model_validate(
        {
            "experience": [
                {
                    "company": "Example Corp",
                    "title": "Engineer",
                    "dates": {
                        "start": {"raw": "2020", "year": 2020, "month": 5},
                    },
                    "evidenceIds": [item.id],
                }
            ]
        }
    )
    result = validate_resume(profile, {item.id: item}, {})
    assert any("month not present in raw" in warning for warning in result.warnings)


def test_result_type_is_a_resume_validation() -> None:
    sources, evidence, profile = load_resume_fixture("supported.json")
    assert isinstance(validate_resume(profile, evidence, sources), ResumeValidation)


# ASCII-only source (checked during review): no typographic characters.
