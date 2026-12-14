"""Claim-ledger validation: quote support, statuses, and no text leakage (T-019)."""

import json

import pytest

from schemas.evidence import (
    Claim,
    ClaimKind,
    ClaimLedger,
    ClaimStatus,
    EvidenceItem,
    EvidenceSourceType,
    SourceLocator,
)
from validators.claims import validate_ledger
from validators.evidence import build_evidence_item

SENTINEL = "CANARY_EVIDENCE_TEXT_SENTINEL"

SOURCES = {"src_resume_0001": "Experience:\nBuilt the billing migration.\nWorked on payments."}

DOC_LOCATOR = SourceLocator(page=1, line_start=2, line_end=3)


def document_evidence(text: str = "Built the billing migration.") -> EvidenceItem:
    return build_evidence_item(
        EvidenceSourceType.RESUME, "src_resume_0001", DOC_LOCATOR, text
    )


def user_evidence(text: str = "User confirmed a two-week notice period.") -> EvidenceItem:
    return build_evidence_item(
        EvidenceSourceType.USER_CONFIRMED, "src_user_0001", None, text
    )


def claim(
    status: ClaimStatus,
    evidence_ids: list[str] | None = None,
    claim_id: str = "clm_0123456789abcdef",
) -> Claim:
    return Claim(
        id=claim_id,
        text="The candidate led the billing migration.",
        kind=ClaimKind.ACHIEVEMENT,
        status=status,
        evidence_ids=[] if evidence_ids is None else evidence_ids,
    )


def ledger(claims: list[Claim], evidence: list[EvidenceItem]) -> ClaimLedger:
    return ClaimLedger(claims=claims, evidence=evidence)


def test_exact_quote_is_supported() -> None:
    item = document_evidence()
    result = validate_ledger(ledger([claim(ClaimStatus.SUPPORTED, [item.id])], [item]), SOURCES)
    assert result.valid is True
    assert result.unsupported_claim_ids == []
    assert result.fabricated_evidence_ids == []


def test_whitespace_and_case_normalized_quotes_pass() -> None:
    item = document_evidence("BUILT  the billing\tmigration.")
    result = validate_ledger(ledger([claim(ClaimStatus.SUPPORTED, [item.id])], [item]), SOURCES)
    assert result.valid is True


def test_fabricated_quote_fails_and_records_the_evidence_id() -> None:
    item = document_evidence("Led the billing migration.")
    result = validate_ledger(ledger([claim(ClaimStatus.SUPPORTED, [item.id])], [item]), SOURCES)
    assert result.valid is False
    assert result.unsupported_claim_ids == ["clm_0123456789abcdef"]
    assert result.fabricated_evidence_ids == [item.id]


def test_supported_claim_without_evidence_fails() -> None:
    result = validate_ledger(ledger([claim(ClaimStatus.SUPPORTED)], []), SOURCES)
    assert result.valid is False
    assert result.unsupported_claim_ids == ["clm_0123456789abcdef"]


def test_missing_source_fails() -> None:
    item = document_evidence()
    result = validate_ledger(
        ledger([claim(ClaimStatus.SUPPORTED, [item.id])], [item]), {}
    )
    assert result.valid is False
    assert result.unsupported_claim_ids
    assert any("source missing" in warning for warning in result.warnings)


def test_unknown_and_user_confirmed_are_distinct() -> None:
    confirmed = user_evidence()
    unknown_claim = claim(ClaimStatus.UNKNOWN, claim_id="clm_1111111111111111")
    confirmed_claim = claim(
        ClaimStatus.USER_CONFIRMED,
        [confirmed.id],
        claim_id="clm_2222222222222222",
    )
    result = validate_ledger(ledger([unknown_claim, confirmed_claim], [confirmed]), SOURCES)

    assert result.valid is True
    assert result.unknown_claim_ids == ["clm_1111111111111111"]
    assert result.user_confirmed_claim_ids == ["clm_2222222222222222"]
    assert result.unknown_claim_ids != result.user_confirmed_claim_ids


def test_user_confirmed_requires_user_confirmed_evidence() -> None:
    item = document_evidence()
    result = validate_ledger(
        ledger([claim(ClaimStatus.USER_CONFIRMED, [item.id])], [item]), SOURCES
    )
    assert result.valid is False
    assert result.unsupported_claim_ids == ["clm_0123456789abcdef"]


def test_unsupported_claim_is_reported() -> None:
    result = validate_ledger(ledger([claim(ClaimStatus.UNSUPPORTED)], []), SOURCES)
    # A declared-unsupported claim is recorded and keeps the ledger from being clean.
    assert result.valid is False
    assert result.unsupported_claim_ids == ["clm_0123456789abcdef"]


def test_missing_evidence_id_is_fabricated() -> None:
    result = validate_ledger(
        ledger([claim(ClaimStatus.SUPPORTED, ["ev_ffffffffffffffff"])], []), SOURCES
    )
    assert result.valid is False
    assert result.fabricated_evidence_ids == ["ev_ffffffffffffffff"]


def test_mismatched_evidence_id_fails() -> None:
    genuine = document_evidence()
    spoofed = EvidenceItem(
        id="ev_0000000000000000",
        source_type=genuine.source_type,
        source_id=genuine.source_id,
        locator=genuine.locator,
        text=genuine.text,
    )
    result = validate_ledger(
        ledger([claim(ClaimStatus.SUPPORTED, [spoofed.id])], [spoofed]), SOURCES
    )
    assert result.valid is False
    assert result.id_mismatch_evidence_ids == ["ev_0000000000000000"]


def test_duplicate_evidence_ids_fail() -> None:
    item = document_evidence()
    result = validate_ledger(
        ledger([claim(ClaimStatus.SUPPORTED, [item.id])], [item, item]), SOURCES
    )
    assert result.valid is False
    assert result.duplicate_evidence_ids == [item.id]


def test_validation_never_contains_evidence_text(caplog: pytest.LogCaptureFixture) -> None:
    item = document_evidence(SENTINEL)
    result = validate_ledger(ledger([claim(ClaimStatus.SUPPORTED, [item.id])], [item]), SOURCES)
    rendered = repr(result)
    assert SENTINEL not in rendered
    assert SENTINEL not in caplog.text
    assert result.fabricated_evidence_ids == [item.id]


def test_ledger_round_trip() -> None:
    item = document_evidence()
    original = ledger([claim(ClaimStatus.SUPPORTED, [item.id])], [item])
    restored = ClaimLedger.model_validate_json(original.model_dump_json())
    assert restored == original
    assert json.loads(original.model_dump_json())["schemaVersion"] == "1.0.0"
