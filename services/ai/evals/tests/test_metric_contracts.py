"""Metric contract rules: explicit undefined values and ID-only details."""

from collections.abc import Callable
from typing import Any

import pytest
from evaluators.classification import f1, precision
from evaluators.extraction import per_field_prf
from evaluators.types import MetricResult

SENTINEL = "CANARY_METRIC_SENTINEL_text"


def test_undefined_requires_a_reason() -> None:
    with pytest.raises(ValueError, match="undefinedReason"):
        MetricResult(name="precision", value=None, n=0)


def test_defined_metric_rejects_a_reason() -> None:
    with pytest.raises(ValueError, match="undefinedReason"):
        MetricResult(name="precision", value=0.5, n=2, undefinedReason="not really")


def test_empty_input_is_undefined_not_zero() -> None:
    result = precision([], [])
    assert result.value is None
    assert result.undefinedReason
    assert result.n == 0


def test_details_never_contain_record_values() -> None:
    references = [{"skills": [SENTINEL]}]
    predictions: list[dict[str, Any]] = [{"skills": []}]
    scores = per_field_prf(references, predictions, ["skills"])
    rendered = repr(scores)
    assert SENTINEL not in rendered


def test_mutated_fixture_value_fails_the_check(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("classification.json")
    case = next(item for item in fixture["cases"] if item["id"] == "perfect_binary")
    result = f1(case["references"], case["predictions"], case["labels"], case["average"])
    expected = case["expected"]["value"]

    def check(value: float | None, wanted: float) -> bool:
        return value is not None and abs(value - wanted) < 1e-9

    assert check(result.value, expected) is True
    assert check(result.value, expected - 0.5) is False
