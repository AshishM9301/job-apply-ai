"""Classification metrics against hand-computed fixtures."""

from collections.abc import Callable
from typing import Any

import pytest
from evaluators.classification import f1, precision, recall
from evaluators.types import MetricResult

METRICS = {"precision": precision, "recall": recall, "f1": f1}


def test_classification_fixture_cases(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("classification.json")
    for case in fixture["cases"]:
        metric = METRICS[case["metric"]]
        result: MetricResult = metric(
            case["references"], case["predictions"], case.get("labels"), case["average"]
        )
        expected = case["expected"]
        if expected["value"] is None:
            assert result.value is None, case["id"]
            assert result.undefinedReason == expected["undefinedReason"], case["id"]
        else:
            assert result.value == pytest.approx(expected["value"], abs=1e-9), case["id"]
        assert result.n == expected["n"], case["id"]


def test_details_are_ids_and_scores_only(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("classification.json")
    case = next(item for item in fixture["cases"] if item["id"] == "partial_multilabel_f1")
    result = f1(case["references"], case["predictions"], case["labels"], case["average"])
    assert result.details
    for detail in result.details:
        assert detail.exampleId.startswith("label:")
        assert isinstance(detail.score, float)
        assert detail.rule is None or "tp=" in detail.rule
