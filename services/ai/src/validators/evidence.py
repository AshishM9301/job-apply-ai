"""Evidence deduplication and conflict detection (T-019A).

Conflicts are detected on the canonical payload used for ID derivation, not
on raw serialized models: normalization-equivalent duplicates share an ID and
merge (first wins), while a true collision (same ID, different canonical
payload) raises.
"""

from schemas.evidence import EvidenceItem, EvidenceSourceType, SourceLocator
from validators.evidence_ids import canonical_evidence_payload, evidence_id


class EvidenceConflictError(Exception):
    """Two evidence items share an ID but differ in payload. Names the ID only."""

    def __init__(self, conflicting_id: str) -> None:
        super().__init__(f"conflicting evidence payload for id {conflicting_id}")
        self.evidence_id = conflicting_id


def build_evidence_item(
    source_type: EvidenceSourceType,
    source_id: str,
    locator: SourceLocator | None,
    text: str,
) -> EvidenceItem:
    """Construct an evidence item with its stable derived ID."""
    return EvidenceItem(
        id=evidence_id(source_type, source_id, locator, text),
        source_type=source_type,
        source_id=source_id,
        locator=locator,
        text=text,
    )


def dedupe_evidence(items: list[EvidenceItem]) -> list[EvidenceItem]:
    """Keep the first occurrence of each ID in order; canonical conflicts raise."""
    seen: dict[str, str] = {}
    result: list[EvidenceItem] = []
    for item in items:
        payload = canonical_evidence_payload(
            item.source_type, item.source_id, item.locator, item.text
        )
        if item.id in seen:
            if seen[item.id] != payload:
                raise EvidenceConflictError(item.id)
            continue
        seen[item.id] = payload
        result.append(item)
    return result
