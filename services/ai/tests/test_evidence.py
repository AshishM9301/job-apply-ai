"""Evidence models, stable IDs, and deduplication (T-019)."""

import pytest
from pydantic import ValidationError

from schemas.evidence import (
    Claim,
    ClaimStatus,
    EvidenceItem,
    EvidenceSourceType,
    SourceLocator,
)
from validators.evidence import EvidenceConflictError, build_evidence_item, dedupe_evidence
from validators.evidence_ids import evidence_id, normalize_evidence_text

SENTINEL = "CANARY_EVIDENCE_TEXT_SENTINEL"

LOCATOR = SourceLocator(page=1, line_start=2, line_end=4)


def test_normalization_is_documented() -> None:
    assert normalize_evidence_text("  A\r\nB\t C  ") == "A B C"
    assert normalize_evidence_text("Ｆｕｌｌ") == "Full"  # NFKC
    assert normalize_evidence_text("Case") == "Case"  # case is preserved


def test_evidence_id_is_stable_for_identical_inputs() -> None:
    first = evidence_id(EvidenceSourceType.RESUME, "src_resume_0001", LOCATOR, "Built it.")
    second = evidence_id(EvidenceSourceType.RESUME, "src_resume_0001", LOCATOR, "Built it.")
    assert first == second
    assert first.startswith("ev_")
    assert len(first) == 19


def test_evidence_id_changes_with_source_locator_or_text() -> None:
    base = evidence_id(EvidenceSourceType.RESUME, "src_resume_0001", LOCATOR, "Built it.")
    assert base != evidence_id(EvidenceSourceType.JD, "src_resume_0001", LOCATOR, "Built it.")
    assert base != evidence_id(EvidenceSourceType.RESUME, "src_resume_0002", LOCATOR, "Built it.")
    assert base != evidence_id(
        EvidenceSourceType.RESUME, "src_resume_0001", SourceLocator(page=2), "Built it."
    )
    assert base != evidence_id(EvidenceSourceType.RESUME, "src_resume_0001", LOCATOR, "Built that.")


def test_whitespace_only_changes_do_not_change_the_id() -> None:
    first = evidence_id(EvidenceSourceType.RESUME, "src_1", LOCATOR, "Built   it.")
    second = evidence_id(EvidenceSourceType.RESUME, "src_1", LOCATOR, " Built it. ")
    assert first == second


def test_dedupe_preserves_order() -> None:
    first = build_evidence_item(EvidenceSourceType.RESUME, "src_1", LOCATOR, "One.")
    second = build_evidence_item(EvidenceSourceType.RESUME, "src_1", LOCATOR, "Two.")
    result = dedupe_evidence([first, second, first])
    assert [item.id for item in result] == [first.id, second.id]


def test_conflicting_duplicate_raises_and_names_the_id_only() -> None:
    first = build_evidence_item(EvidenceSourceType.RESUME, "src_1", LOCATOR, "One.")
    conflicting = EvidenceItem(
        id=first.id,
        source_type=EvidenceSourceType.RESUME,
        source_id="src_1",
        locator=LOCATOR,
        text=SENTINEL,
    )
    with pytest.raises(EvidenceConflictError) as excinfo:
        dedupe_evidence([first, conflicting])
    assert excinfo.value.evidence_id == first.id
    assert SENTINEL not in str(excinfo.value)


def test_normalization_equivalent_duplicates_merge() -> None:
    first = build_evidence_item(EvidenceSourceType.RESUME, "src_1", LOCATOR, "Built it.")
    equivalent = EvidenceItem(
        id=first.id,
        source_type=EvidenceSourceType.RESUME,
        source_id="src_1",
        locator=LOCATOR,
        text="Built  it.",
    )
    result = dedupe_evidence([first, equivalent])
    assert len(result) == 1
    assert result[0] is first


def test_document_evidence_requires_a_locator_pair() -> None:
    with pytest.raises(ValidationError, match="locator pair"):
        EvidenceItem(
            id="ev_0123456789abcdef",
            source_type=EvidenceSourceType.RESUME,
            source_id="src_1",
            locator=None,
            text="No locator.",
        )
    with pytest.raises(ValidationError, match="locator pair"):
        EvidenceItem(
            id="ev_0123456789abcdef",
            source_type=EvidenceSourceType.JD,
            source_id="src_1",
            locator=SourceLocator(page=1),
            text="Only a page.",
        )


def test_user_confirmed_evidence_may_omit_the_locator() -> None:
    item = EvidenceItem(
        id="ev_0123456789abcdef",
        source_type=EvidenceSourceType.USER_CONFIRMED,
        source_id="src_user_0001",
        locator=None,
        text="User confirmed the notice period.",
    )
    assert item.locator is None


def test_locator_bounds_are_rejected() -> None:
    with pytest.raises(ValidationError):
        SourceLocator(line_start=5, line_end=3)
    with pytest.raises(ValidationError):
        SourceLocator(char_start=5, char_end=3)
    with pytest.raises(ValidationError):
        SourceLocator(page=0)


def test_unknown_field_and_bad_enum_are_rejected() -> None:
    with pytest.raises(ValidationError):
        EvidenceItem(
            id="ev_0123456789abcdef",
            source_type=EvidenceSourceType.RESUME,
            source_id="src_1",
            locator=LOCATOR,
            text="Fine.",
            extra="nope",
        )
    with pytest.raises(ValidationError):
        Claim(
            id="clm_0123456789abcdef",
            text="Claim.",
            kind="achievement",
            status="maybe",
        )


def test_claim_evidence_ids_must_be_unique() -> None:
    with pytest.raises(ValidationError, match="unique"):
        Claim(
            id="clm_0123456789abcdef",
            text="Claim.",
            kind="achievement",
            status=ClaimStatus.SUPPORTED,
            evidence_ids=["ev_0123456789abcdef", "ev_0123456789abcdef"],
        )


def test_round_trip() -> None:
    item = build_evidence_item(EvidenceSourceType.RESUME, "src_1", LOCATOR, "Built it.")
    restored = EvidenceItem.model_validate_json(item.model_dump_json())
    assert restored == item
