"""Deterministic claim-ledger validation (T-019).

Quote support is a linear scan per evidence set. The result carries IDs, rule
names, and counts only - never claim or evidence text.

Matching normalization: CRLF/CR to LF, Unicode NFKC, whitespace collapse,
trim, then casefold. Punctuation is preserved and word order is unchanged, so
a paraphrase cannot pass as a quote.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from schemas.evidence import ClaimLedger, ClaimStatus, EvidenceSourceType
from validators.evidence_ids import normalize_evidence_text


def normalize_for_matching(text: str) -> str:
    """Documented quote-matching normalization (see module docstring)."""
    return normalize_evidence_text(text).casefold()


@dataclass(frozen=True)
class LedgerValidation:
    """Outcome of validating one ledger. Contains no claim or evidence text."""

    valid: bool
    unsupported_claim_ids: list[str] = field(default_factory=list)
    unknown_claim_ids: list[str] = field(default_factory=list)
    fabricated_evidence_ids: list[str] = field(default_factory=list)
    user_confirmed_claim_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)


def validate_ledger(
    ledger: ClaimLedger,
    sources: Mapping[str, str],
) -> LedgerValidation:
    """Check claim statuses against evidence and original source text."""
    evidence_by_id = {item.id: item for item in ledger.evidence}

    unsupported: list[str] = []
    unknown: list[str] = []
    fabricated: list[str] = []
    user_confirmed: list[str] = []
    warnings: list[str] = []
    normalized_sources: dict[str, str] = {}

    def normalized_source(source_id: str) -> str | None:
        text = sources.get(source_id)
        if text is None:
            return None
        if source_id not in normalized_sources:
            normalized_sources[source_id] = normalize_for_matching(text)
        return normalized_sources[source_id]

    def add_fabricated(evidence_id: str) -> None:
        if evidence_id not in fabricated:
            fabricated.append(evidence_id)

    for claim in ledger.claims:
        if claim.status is ClaimStatus.UNSUPPORTED:
            unsupported.append(claim.id)
            continue

        if claim.status is ClaimStatus.UNKNOWN:
            unknown.append(claim.id)
            if claim.evidence_ids:
                warnings.append(f"unknown claim {claim.id} cites evidence")
            continue

        cited = [evidence_by_id.get(evidence_id) for evidence_id in claim.evidence_ids]
        missing = [
            evidence_id
            for evidence_id, item in zip(claim.evidence_ids, cited, strict=True)
            if item is None
        ]
        for evidence_id in missing:
            add_fabricated(evidence_id)

        if claim.status is ClaimStatus.USER_CONFIRMED:
            confirmed = [
                item
                for item in cited
                if item is not None
                and item.source_type is EvidenceSourceType.USER_CONFIRMED
            ]
            if missing or not confirmed:
                unsupported.append(claim.id)
                warnings.append(
                    f"user_confirmed claim {claim.id} lacks user_confirmed evidence"
                )
            else:
                user_confirmed.append(claim.id)
            continue

        # ClaimStatus.SUPPORTED: every cited quote must be present in its source.
        if not claim.evidence_ids or missing:
            unsupported.append(claim.id)
            if not claim.evidence_ids:
                warnings.append(f"supported claim {claim.id} has no evidence")
            continue

        quote_failed = False
        for item in cited:
            if item is None:
                continue
            if item.source_type is EvidenceSourceType.USER_CONFIRMED:
                quote_failed = True
                warnings.append(
                    f"supported claim {claim.id} cites user_confirmed evidence {item.id}"
                )
                continue
            source_text = normalized_source(item.source_id)
            if source_text is None:
                quote_failed = True
                warnings.append(f"source missing for evidence {item.id}")
                continue
            if normalize_for_matching(item.text) not in source_text:
                quote_failed = True
                add_fabricated(item.id)
        if quote_failed:
            unsupported.append(claim.id)

    counts = {
        "claims": len(ledger.claims),
        "evidence": len(ledger.evidence),
        "unsupported": len(unsupported),
        "unknown": len(unknown),
        "userConfirmed": len(user_confirmed),
        "fabricatedEvidence": len(fabricated),
    }
    return LedgerValidation(
        valid=not unsupported and not fabricated,
        unsupported_claim_ids=unsupported,
        unknown_claim_ids=unknown,
        fabricated_evidence_ids=fabricated,
        user_confirmed_claim_ids=user_confirmed,
        warnings=warnings,
        counts=counts,
    )
