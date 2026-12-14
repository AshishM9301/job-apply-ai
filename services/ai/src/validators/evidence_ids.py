"""Stable evidence IDs (T-019).

An ID is ``ev_`` plus the first 16 hex characters of SHA-256 over a canonical
JSON payload (sorted keys, compact separators, UTF-8, non-ASCII preserved).
The same source type, source ID, locator, and normalized text always produce
the same ID; any change produces a different one.
"""

import hashlib
import json
import unicodedata

from schemas.evidence import EvidenceSourceType, SourceLocator

ID_HEX_LENGTH = 16


def normalize_evidence_text(text: str) -> str:
    """Documented normalization for ID derivation.

    Steps: CRLF/CR to LF, Unicode NFKC, collapse every whitespace run to one
    space, trim. Case is preserved (a casing change is a text change and must
    change the ID); the quote validator casefolds separately for matching.
    """
    unified = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = unicodedata.normalize("NFKC", unified)
    return " ".join(normalized.split())


def canonical_evidence_payload(
    source_type: EvidenceSourceType,
    source_id: str,
    locator: SourceLocator | None,
    text: str,
) -> str:
    """Canonical JSON used for hashing (documented for reproducibility)."""
    payload = {
        "sourceType": source_type.value,
        "sourceId": source_id,
        "locator": locator.model_dump(mode="json", by_alias=True) if locator else None,
        "text": normalize_evidence_text(text),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def evidence_id(
    source_type: EvidenceSourceType,
    source_id: str,
    locator: SourceLocator | None,
    text: str,
) -> str:
    """Return the stable ``ev_<16 hex>`` ID for the given provenance and text."""
    payload = canonical_evidence_payload(source_type, source_id, locator, text)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return "ev_" + digest[:ID_HEX_LENGTH]
