"""Classification metrics for binary and multi-label predictions (T-013A)."""

from collections.abc import Iterable, Sequence
from typing import Literal

from evaluators.stats import wilson_interval
from evaluators.types import MetricDetail, MetricResult

Average = Literal["micro", "macro"]

# Explicit label ordering is required for macro averaging; the default is the
# sorted union of every label seen in references or predictions.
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


def _evaluate(
    name: str,
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None,
    average: Average,
) -> MetricResult:
    counts = classification_counts(references, predictions, labels)
    n = len(references)

    if average == "micro":
        tp = sum(item["tp"] for item in counts.values())
        fp = sum(item["fp"] for item in counts.values())
        fn = sum(item["fn"] for item in counts.values())
        if name == "precision":
            denominator = tp + fp
        elif name == "recall":
            denominator = tp + fn
        else:
            denominator = 2 * tp + fp + fn
        if denominator == 0:
            return MetricResult(
                name=name,
                value=None,
                n=n,
                undefinedReason="no positive references or predictions",
            )
        value = tp / denominator if name in ("precision", "recall") else 2 * tp / denominator
        ci = wilson_interval(tp, tp + fp) if name == "precision" else None
        details = [
            MetricDetail(
                exampleId=f"label:{label}",
                score=(
                    item["tp"] / (item["tp"] + item["fp"])
                    if item["tp"] + item["fp"]
                    else 0.0
                ),
                rule=f"tp={item['tp']},fp={item['fp']},fn={item['fn']}",
            )
            for label, item in sorted(counts.items())
        ]
        return MetricResult(name=name, value=value, n=n, ci=ci, details=details)

    # Macro: average over labels present in the references (documented rule).
    per_label: list[float] = []
    for _label, item in sorted(counts.items()):
        tp, fp, fn = item["tp"], item["fp"], item["fn"]
        if tp + fn == 0:
            continue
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
    return MetricResult(
        name=f"{name}_macro",
        value=sum(per_label) / len(per_label),
        n=n,
        details=[
            MetricDetail(
                exampleId=f"label:{label}",
                score=(
                    item["tp"] / (item["tp"] + item["fp"])
                    if item["tp"] + item["fp"]
                    else 0.0
                ),
                rule=f"tp={item['tp']},fp={item['fp']},fn={item['fn']}",
            )
            for label, item in sorted(counts.items())
        ],
    )


def precision(
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None = None,
    average: Average = "micro",
) -> MetricResult:
    """Precision; undefined when there are no predicted positives."""
    return _evaluate("precision", references, predictions, labels, average)


def recall(
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None = None,
    average: Average = "micro",
) -> MetricResult:
    """Recall; undefined when there are no positive references."""
    return _evaluate("recall", references, predictions, labels, average)


def f1(
    references: Sequence[Iterable[str]],
    predictions: Sequence[Iterable[str]],
    labels: Sequence[str] | None = None,
    average: Average = "micro",
) -> MetricResult:
    """F1; undefined when there are no positives on either side."""
    return _evaluate("f1", references, predictions, labels, average)
