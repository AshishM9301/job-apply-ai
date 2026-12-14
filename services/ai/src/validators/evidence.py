"""Evidence deduplication and conflict detection (T-019)."""

from schemas.evidence import EvidenceItem, EvidenceSourceType, SourceLocator
from validators.evidence_ids import evidence_id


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
    """Keep the first occurrence of each ID in order; different payloads raise."""
    seen: dict[str, str] = {}
    result: list[EvidenceItem] = []
    for item in items:
        payload = item.model_dump_json(exclude={"id"})
        if item.id in seen:
            if seen[item.id] != payload:
                raise EvidenceConflictError(item.id)
            continue
        seen[item.id] = payload
        result.append(item)
    return result
