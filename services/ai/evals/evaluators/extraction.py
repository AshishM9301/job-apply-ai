"""Field-level extraction metrics (T-013A).

Normalization (documented): Unicode NFKC, case folding, punctuation replaced by
spaces, whitespace collapsed, surrounding whitespace stripped. Dates and
employers are therefore compared on normalized text, not on formatting.
"""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from evaluators.stats import bootstrap_ratio_ci, wilson_interval
from evaluators.types import MetricDetail, MetricResult

_PUNCTUATION_RE = re.compile(r"[^\w\s]")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_value(value: str) -> str:
    """Documented normalization shared by every extraction metric."""
    text = unicodedata.normalize("NFKC", value).casefold()
    text = _PUNCTUATION_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _as_set(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, list):
        return {normalize_value(str(item)) for item in value if str(item).strip()}
    return {normalize_value(str(value))} - {""}


def field_exact_match(
    references: Sequence[Mapping[str, Any]],
    predictions: Sequence[Mapping[str, Any]],
    fields: Sequence[str],
    example_ids: Sequence[str] | None = None,
) -> MetricResult:
    """Fraction of field comparisons that match after normalization."""
    if len(references) != len(predictions):
        raise ValueError("references and predictions must have the same length")
    ids = _example_ids(len(references), example_ids)
    if not fields:
        raise ValueError("fields must not be empty")

    matched = 0
    total = 0
    details: list[MetricDetail] = []
    for example_id, reference, prediction in zip(ids, references, predictions, strict=True):
        hits = 0
        for field_name in fields:
            total += 1
            if _as_set(reference.get(field_name)) == _as_set(prediction.get(field_name)):
                matched += 1
                hits += 1
        details.append(
            MetricDetail(
                exampleId=example_id,
                score=hits / len(fields),
                rule="exact_match",
            )
        )
    if total == 0:
        return MetricResult(
            name="field_exact_match", value=None, n=0, undefinedReason="no field comparisons"
        )
    return MetricResult(
        name="field_exact_match",
        value=matched / total,
        n=total,
        ci=wilson_interval(matched, total),
        details=details,
    )


@dataclass(frozen=True)
class FieldScores:
    """Precision/recall/F1 for one field over sets of extracted items."""

    precision: MetricResult
    recall: MetricResult
    f1: MetricResult


def per_field_prf(
    references: Sequence[Mapping[str, Any]],
    predictions: Sequence[Mapping[str, Any]],
    fields: Sequence[str],
    example_ids: Sequence[str] | None = None,
) -> dict[str, FieldScores]:
    """Per-field precision/recall/F1 over sets of extracted items."""
    if len(references) != len(predictions):
        raise ValueError("references and predictions must have the same length")
    ids = _example_ids(len(references), example_ids)
    scores: dict[str, FieldScores] = {}
    for field_name in fields:
        tp = fp = fn = 0
        per_example: list[tuple[int, int, int]] = []
        for reference, prediction in zip(references, predictions, strict=True):
            reference_set = _as_set(reference.get(field_name))
            prediction_set = _as_set(prediction.get(field_name))
            example_tp = len(reference_set & prediction_set)
            example_fp = len(prediction_set - reference_set)
            example_fn = len(reference_set - prediction_set)
            tp += example_tp
            fp += example_fp
            fn += example_fn
            per_example.append((example_tp, example_fp, example_fn))
        scores[field_name] = FieldScores(
            precision=_ratio(
                "precision", field_name, tp, tp + fp, len(ids), tp, fp, fn, per_example
            ),
            recall=_ratio("recall", field_name, tp, tp + fn, len(ids), tp, fp, fn, per_example),
            f1=_ratio(
                "f1", field_name, 2 * tp, 2 * tp + fp + fn, len(ids), tp, fp, fn, per_example
            ),
        )
    return scores


def field_accounting(
    references: Sequence[Mapping[str, Any]],
    predictions: Sequence[Mapping[str, Any]],
    fields: Sequence[str],
    example_ids: Sequence[str] | None = None,
) -> MetricResult:
    """Missing (fn), extra (fp), and incorrect (both present but different) fields."""
    if len(references) != len(predictions):
        raise ValueError("references and predictions must have the same length")
    ids = _example_ids(len(references), example_ids)
    details: list[MetricDetail] = []
    total_errors = 0
    for field_name in fields:
        missing = extra = incorrect = 0
        for reference, prediction in zip(references, predictions, strict=True):
            reference_set = _as_set(reference.get(field_name))
            prediction_set = _as_set(prediction.get(field_name))
            missing += len(reference_set - prediction_set)
            extra += len(prediction_set - reference_set)
            if reference_set and prediction_set and reference_set != prediction_set:
                incorrect += 1
        total_errors += missing + extra + incorrect
        details.append(
            MetricDetail(
                exampleId=f"field:{field_name}",
                score=float(missing + extra + incorrect),
                rule=f"missing={missing},extra={extra},incorrect={incorrect}",
            )
        )
    return MetricResult(name="field_accounting", value=float(total_errors), n=len(ids),
                        details=details)


def _ratio(
    name: str,
    field_name: str,
    numerator: int,
    denominator: int,
    n: int,
    tp: int,
    fp: int,
    fn: int,
    per_example: list[tuple[int, int, int]],
) -> MetricResult:
    metric_name = f"{field_name}_{name}"
    if denominator == 0:
        return MetricResult(
            name=metric_name,
            value=None,
            n=n,
            undefinedReason="no extracted or gold items",
        )
    ci: tuple[float, float] | None = None
    if name == "precision":
        ci = wilson_interval(tp, tp + fp)
    elif name == "recall":
        ci = wilson_interval(tp, tp + fn)
    else:
        ci = bootstrap_ratio_ci(
            [2 * example[0] for example in per_example],
            [2 * example[0] + example[1] + example[2] for example in per_example],
        )
    return MetricResult(
        name=metric_name,
        value=numerator / denominator,
        n=n,
        ci=ci,
        details=[
            MetricDetail(
                exampleId=f"field:{field_name}",
                score=numerator / denominator,
                rule=f"tp={tp},fp={fp},fn={fn}",
            )
        ],
    )


def _example_ids(count: int, example_ids: Sequence[str] | None) -> list[str]:
    if example_ids is None:
        return [f"ex{index}" for index in range(count)]
    if len(example_ids) != count:
        raise ValueError("example_ids must match the number of examples")
    return list(example_ids)
