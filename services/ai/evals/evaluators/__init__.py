"""Deterministic evaluation metric adapters (T-013A).

Every metric is pure, reports ``n``, and represents undefined cases explicitly
(``MetricResult.value is None`` plus a reason). No metric reads files, the
environment, the network, or a model.
"""

from evaluators import (
    claims,
    classification,
    extraction,
    retrieval,
    stats,
    structured,
    workflow,
)
from evaluators.types import MetricDetail, MetricResult

__all__ = [
    "MetricDetail",
    "MetricResult",
    "claims",
    "classification",
    "extraction",
    "retrieval",
    "stats",
    "structured",
    "workflow",
]
