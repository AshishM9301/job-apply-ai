"""Claim/evidence metrics (T-013A, corrected in T-013A1).

Verdicts are ``"supported"`` or ``"unsupported"``. Rates are proportions with a
Wilson interval. The verifier rates follow ``EVALS.md`` §5.1 exactly:

- verifier false positive = **valid claims incorrectly rejected / valid claims**
  (gold supported, predicted unsupported);
- verifier false negative = **unsupported claims incorrectly accepted /
  unsupported claims** (gold unsupported, predicted supported).

``accepted_unsupported_claims`` is a blocking count: any value above zero blocks
a gate regardless of other metrics.
"""

from collections.abc import Sequence

from evaluators.stats import wilson_interval
from evaluators.types import MetricDetail, MetricResult

SUPPORTED = "supported"
UNSUPPORTED = "unsupported"


def _validate(
    gold: Sequence[str], predicted: Sequence[str], example_ids: Sequence[str] | None
) -> list[str]:
    if len(gold) != len(predicted):
        raise ValueError("gold and predicted must have the same length")
    for verdict in list(gold) + list(predicted):
        if verdict not in (SUPPORTED, UNSUPPORTED):
            raise ValueError(f"unknown verdict: {verdict!r}")
    if example_ids is None:
        return [f"ex{index}" for index in range(len(gold))]
    if len(example_ids) != len(gold):
        raise ValueError("example_ids must match the number of examples")
    return list(example_ids)


def _proportion(name: str, hits: int, total: int, ids: list[str]) -> MetricResult:
    if total == 0:
        return MetricResult(name=name, value=None, n=0, undefinedReason="no examples in class")
    return MetricResult(
        name=name,
        value=hits / total,
        n=total,
        ci=wilson_interval(hits, total),
        details=[MetricDetail(exampleId=item, score=1.0, rule=name) for item in ids],
    )


def supported_rate(
    gold: Sequence[str], predicted: Sequence[str], example_ids: Sequence[str] | None = None
) -> MetricResult:
    """Share of gold-supported claims the verifier kept as supported."""
    ids = _validate(gold, predicted, example_ids)
    pairs = list(zip(gold, predicted, strict=True))
    totals = [(index, g, p) for index, (g, p) in enumerate(pairs) if g == SUPPORTED]
    hits = [ids[index] for index, g, p in totals if p == SUPPORTED]
    return _proportion("supported_rate", len(hits), len(totals), hits)


def unsupported_rate(
    gold: Sequence[str], predicted: Sequence[str], example_ids: Sequence[str] | None = None
) -> MetricResult:
    """Share of gold-unsupported claims the verifier correctly rejected."""
    ids = _validate(gold, predicted, example_ids)
    totals = [
        (i, g, p) for i, (g, p) in enumerate(zip(gold, predicted, strict=True)) if g == UNSUPPORTED
    ]
    hits = [ids[index] for index, g, p in totals if p == UNSUPPORTED]
    return _proportion("unsupported_rate", len(hits), len(totals), hits)


def verifier_false_positive_rate(
    gold: Sequence[str], predicted: Sequence[str], example_ids: Sequence[str] | None = None
) -> MetricResult:
    """Valid claims incorrectly rejected: predicted unsupported, gold supported."""
    ids = _validate(gold, predicted, example_ids)
    totals = [
        (i, g, p) for i, (g, p) in enumerate(zip(gold, predicted, strict=True)) if g == SUPPORTED
    ]
    hits = [ids[index] for index, g, p in totals if p == UNSUPPORTED]
    return _proportion("verifier_false_positive_rate", len(hits), len(totals), hits)


def verifier_false_negative_rate(
    gold: Sequence[str], predicted: Sequence[str], example_ids: Sequence[str] | None = None
) -> MetricResult:
    """Unsupported claims incorrectly accepted: predicted supported, gold unsupported."""
    ids = _validate(gold, predicted, example_ids)
    totals = [
        (i, g, p) for i, (g, p) in enumerate(zip(gold, predicted, strict=True)) if g == UNSUPPORTED
    ]
    hits = [ids[index] for index, g, p in totals if p == SUPPORTED]
    return _proportion("verifier_false_negative_rate", len(hits), len(totals), hits)


def accepted_unsupported_claims(
    gold: Sequence[str], predicted: Sequence[str], example_ids: Sequence[str] | None = None
) -> MetricResult:
    """Blocking count of unsupported claims accepted as supported."""
    ids = _validate(gold, predicted, example_ids)
    offenders = [
        ids[index]
        for index, (g, p) in enumerate(zip(gold, predicted, strict=True))
        if g == UNSUPPORTED and p == SUPPORTED
    ]
    return MetricResult(
        name="accepted_unsupported_claims",
        value=float(len(offenders)),
        n=len(gold),
        details=[
            MetricDetail(exampleId=item, score=1.0, rule="accepted_unsupported")
            for item in offenders
        ],
    )
