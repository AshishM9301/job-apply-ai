"""Retrieval metrics for ranked ID lists (T-013A).

Ranked IDs are the authoritative order (there are no scores, so ties are broken
by the provided order). Duplicate ranked IDs are rejected with ``ValueError``.
"""

from collections.abc import Iterable, Sequence

from evaluators.stats import bootstrap_ci, wilson_interval
from evaluators.types import MetricResult


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def rank_ids(ids: Sequence[str], scores: Sequence[float]) -> list[str]:
    """Stable ranking by descending score: equal scores keep input order."""
    if len(ids) != len(scores):
        raise ValueError("ids and scores must have the same length")
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate ids are not allowed")
    order = sorted(range(len(ids)), key=lambda index: (-scores[index], index))
    return [ids[index] for index in order]


def _validate(ranked_ids: Sequence[str], relevant_ids: Iterable[str], k: int) -> set[str]:
    if k <= 0:
        raise ValueError("k must be positive")
    if len(set(ranked_ids)) != len(ranked_ids):
        raise ValueError("duplicate ranked ids are not allowed")
    return set(relevant_ids)


def recall_at_k(ranked_ids: Sequence[str], relevant_ids: Iterable[str], k: int) -> MetricResult:
    """Fraction of relevant IDs found in the top k; undefined without relevant IDs."""
    relevant = _validate(ranked_ids, relevant_ids, k)
    if not relevant:
        return MetricResult(
            name=f"recall@{k}", value=None, n=0, undefinedReason="no relevant ids"
        )
    found = len(relevant & set(ranked_ids[:k]))
    return MetricResult(
        name=f"recall@{k}",
        value=found / len(relevant),
        n=len(relevant),
        ci=wilson_interval(found, len(relevant)),
    )


def precision_at_k(ranked_ids: Sequence[str], relevant_ids: Iterable[str], k: int) -> MetricResult:
    """Fraction of the top k that is relevant; undefined for an empty ranking."""
    relevant = _validate(ranked_ids, relevant_ids, k)
    if not ranked_ids:
        return MetricResult(
            name=f"precision@{k}", value=None, n=0, undefinedReason="empty ranking"
        )
    top = ranked_ids[:k]
    hits = len(relevant & set(top))
    return MetricResult(
        name=f"precision@{k}",
        value=hits / len(top),
        n=len(top),
        ci=wilson_interval(hits, len(top)),
    )


def mrr(ranked_ids: Sequence[str], relevant_ids: Iterable[str]) -> MetricResult:
    """Reciprocal rank of the first relevant ID; undefined without relevant IDs.

    A single query has one score, so its seeded bootstrap interval is
    degenerate (``(value, value)``); the interval becomes informative when MRR
    is aggregated over queries.
    """
    relevant = _validate(ranked_ids, relevant_ids, 1)
    if not relevant:
        return MetricResult(name="mrr", value=None, n=0, undefinedReason="no relevant ids")
    value = 0.0
    for position, item in enumerate(ranked_ids, start=1):
        if item in relevant:
            value = 1 / position
            break
    return MetricResult(
        name="mrr",
        value=value,
        n=len(relevant),
        ci=bootstrap_ci([value], _mean),
    )
