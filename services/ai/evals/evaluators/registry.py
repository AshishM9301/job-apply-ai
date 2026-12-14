"""Adapter registry: component dataset ID -> primary metric adapter (T-013A).

``injection_security`` is a security corpus, not a quality component: its gate
is the zero-tolerance adversarial suite (T-013D), so it has no quality adapter.
"""

from collections.abc import Callable

from evaluators import claims, classification, extraction, retrieval, structured, workflow

COMPONENT_ADAPTERS: dict[str, Callable[..., object]] = {
    "resume_extraction": extraction.field_exact_match,
    "jd_extraction": extraction.field_exact_match,
    "retrieval": retrieval.recall_at_k,
    "claim_verification": claims.accepted_unsupported_claims,
    "structured_output": structured.structured_output_validity,
    "questionnaire": extraction.field_exact_match,
    "gap_identification": classification.f1,
    "resume_generation": claims.accepted_unsupported_claims,
    "routing": workflow.tool_selection_accuracy,
}

SECURITY_DATASETS = ("injection_security", "adversarial_security")
