"""Classification metrics for binary and multi-label predictions (T-013A1).

Interval policy (Manager decision, 2026-12-14):
- single binomial proportions (micro precision/recall) use Wilson intervals;
- F1 and macro averages use a seeded percentile bootstrap
  (``DEFAULT_BOOTSTRAP_SEED``), because they are not single proportions.

Macro averaging includes only labels with at least one positive reference;
the included label set is recorded in ``details`` (``exampleId="labels_included"``).
"""

from collections.abc import Iterable, Sequence
from typing import Literal

from evaluators.stats import (
    DEFAULT_BOOTSTRAP_SEED,
    bootstrap_ci,
    bootstrap_ratio_ci,
    wilson_interval,
)
from evaluators.types import MetricDetail, MetricResult

Average = Literal["micro", "macro"]

Counts = dict[str, dict[str, int]]


def classification_counts(
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None = None,
) -> Counts:
    """Per-label tp/fp/fn counts. Inputs are sets of labels per example."""
    if len(references) != len(predictions):
        raise ValueError("references and predictions must have the same length")
    ordered = list(labels) if labels is not None else sorted(
        {label for item in references for label in item}
        | {label for item in predictions for label in item}
    )
    counts: Counts = {label: {"tp": 0, "fp": 0, "fn": 0} for label in ordered}
    for reference, prediction in zip(references, predictions, strict=True):
        reference_set = set(reference)
        prediction_set = set(prediction)
        for label in ordered:
            in_reference = label in reference_set
            in_prediction = label in prediction_set
            if in_reference and in_prediction:
                counts[label]["tp"] += 1
            elif in_prediction:
                counts[label]["fp"] += 1
            elif in_reference:
                counts[label]["fn"] += 1
    return counts


def _per_example_counts(
    references: Sequence[Iterable[str]], predictions: Sequence[Iterable[str]]
) -> list[tuple[int, int, int]]:
    per_example: list[tuple[int, int, int]] = []
    for reference, prediction in zip(references, predictions, strict=True):
        reference_set = set(reference)
        prediction_set = set(prediction)
        per_example.append(
            (
                len(reference_set & prediction_set),
                len(prediction_set - reference_set),
                len(reference_set - prediction_set),
            )
        )
    return per_example


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def _label_details(counts: Counts) -> list[MetricDetail]:
    return [
        MetricDetail(
            exampleId=f"label:{label}",
            score=(item["tp"] / (item["tp"] + item["fp"])) if item["tp"] + item["fp"] else 0.0,
            rule=f"tp={item['tp']},fp={item['fp']},fn={item['fn']}",
        )
        for label, item in sorted(counts.items())
    ]


def _evaluate(
    name: str,
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None,
    average: Average,
    seed: int,
) -> MetricResult:
    counts = classification_counts(references, predictions, labels)
    n = len(references)

    if average == "micro":
        tp = sum(item["tp"] for item in counts.values())
        fp = sum(item["fp"] for item in counts.values())
        fn = sum(item["fn"] for item in counts.values())
        denominator = (tp + fp) if name == "precision" else (tp + fn) if name == "recall" else (
            2 * tp + fp + fn
        )
        if denominator == 0:
            return MetricResult(
                name=name,
                value=None,
                n=n,
                undefinedReason="no positive references or predictions",
            )
        value = tp / denominator if name in ("precision", "recall") else 2 * tp / denominator
        ci: tuple[float, float] | None = None
        if name == "precision" and tp + fp > 0:
            ci = wilson_interval(tp, tp + fp)
        elif name == "recall" and tp + fn > 0:
            ci = wilson_interval(tp, tp + fn)
        elif name == "f1":
            per_example = _per_example_counts(references, predictions)
            ci = bootstrap_ratio_ci(
                [2 * item[0] for item in per_example],
                [2 * item[0] + item[1] + item[2] for item in per_example],
                seed=seed,
            )
        return MetricResult(name=name, value=value, n=n, ci=ci, details=_label_details(counts))

    # Macro: average over labels present in the references (documented rule).
    per_label: list[float] = []
    included: list[str] = []
    for label, item in sorted(counts.items()):
        tp, fp, fn = item["tp"], item["fp"], item["fn"]
        if tp + fn == 0:
            continue
        included.append(label)
        if name == "precision":
            per_label.append(tp / (tp + fp) if tp + fp else 0.0)
        elif name == "recall":
            per_label.append(tp / (tp + fn))
        else:
            denominator = 2 * tp + fp + fn
            per_label.append(2 * tp / denominator if denominator else 0.0)
    if not per_label:
        return MetricResult(
            name=f"{name}_macro",
            value=None,
            n=n,
            undefinedReason="no labels with positive references",
        )
    value = _mean(per_label)
    return MetricResult(
        name=f"{name}_macro",
        value=value,
        n=n,
        ci=bootstrap_ci(per_label, _mean, seed=seed),
        details=_label_details(counts)
        + [
            MetricDetail(
                exampleId="labels_included",
                score=float(len(included)),
                rule=",".join(included),
            )
        ],
    )


def precision(
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None = None,
    average: Average = "micro",
) -> MetricResult:
    """Precision; undefined when there are no predicted positives."""
    return _evaluate("precision", references, predictions, labels, average, DEFAULT_BOOTSTRAP_SEED)


def recall(
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None = None,
    average: Average = "micro",
) -> MetricResult:
    """Recall; undefined when there are no positive references."""
    return _evaluate("recall", references, predictions, labels, average, DEFAULT_BOOTSTRAP_SEED)


def f1(
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None = None,
    average: Average = "micro",
    seed: int = DEFAULT_BOOTSTRAP_SEED,
) -> MetricResult:
    """F1; undefined when there are no positives on either side.

    ``seed`` controls the bootstrap interval only.
    """
    return _evaluate("f1", references, predictions, labels, average, seed)
