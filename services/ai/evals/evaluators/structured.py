"""Structured-output metrics (T-013A)."""

from collections.abc import Sequence
from dataclasses import dataclass

from evaluators.stats import wilson_interval
from evaluators.types import MetricDetail, MetricResult


@dataclass(frozen=True)
class StructuredOutcome:
    """Per-example structured-output result."""

    exampleId: str
    firstPassValid: bool
    repairedValid: bool
    accepted: bool


def _empty(name: str) -> MetricResult:
    """Data-undefined input policy: explicit None plus reason, never ValueError."""
    return MetricResult(name=name, value=None, n=0, undefinedReason="no examples")


def structured_output_validity(outcomes: Sequence[StructuredOutcome]) -> MetricResult:
    """First-pass validity rate with a Wilson interval."""
    if not outcomes:
        return _empty("structured_output_validity")
    valid = sum(1 for item in outcomes if item.firstPassValid)
    return MetricResult(
        name="structured_output_validity",
        value=valid / len(outcomes),
        n=len(outcomes),
        ci=wilson_interval(valid, len(outcomes)),
        details=[
            MetricDetail(exampleId=item.exampleId, score=1.0 if item.firstPassValid else 0.0,
                         rule="first_pass")
            for item in outcomes
        ],
    )


def post_repair_validity(outcomes: Sequence[StructuredOutcome]) -> MetricResult:
    """Validity after at most one repair (first pass or repaired)."""
    if not outcomes:
        return _empty("post_repair_validity")
    valid = sum(1 for item in outcomes if item.firstPassValid or item.repairedValid)
    return MetricResult(
        name="post_repair_validity",
        value=valid / len(outcomes),
        n=len(outcomes),
        ci=wilson_interval(valid, len(outcomes)),
        details=[
            MetricDetail(
                exampleId=item.exampleId,
                score=1.0 if (item.firstPassValid or item.repairedValid) else 0.0,
                rule="post_repair",
            )
            for item in outcomes
        ],
    )


def invalid_accepted_count(outcomes: Sequence[StructuredOutcome]) -> MetricResult:
    """Blocking count of invalid outputs that were accepted anyway."""
    if not outcomes:
        return _empty("invalid_accepted_count")
    offenders = [
        item.exampleId
        for item in outcomes
        if item.accepted and not (item.firstPassValid or item.repairedValid)
    ]
    return MetricResult(
        name="invalid_accepted_count",
        value=float(len(offenders)),
        n=len(outcomes),
        details=[
            MetricDetail(exampleId=item, score=1.0, rule="invalid_accepted")
            for item in offenders
        ],
    )
