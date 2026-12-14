"""Extraction metrics against hand-computed fixtures."""

from collections.abc import Callable
from typing import Any

import pytest
from evaluators.extraction import (
    field_accounting,
    field_exact_match,
    normalize_value,
    per_field_prf,
)


def test_normalization_is_documented() -> None:
    assert normalize_value("  Senior  Engineer! ") == "senior engineer"
    assert normalize_value("2020-01") == "2020 01"


def test_extraction_fixture(
    load_metric_fixture: Callable[[str], dict[str, Any]],
    assert_ci_bounds: Callable[[Any], None],
) -> None:
    fixture = load_metric_fixture("extraction.json")
    case = fixture["cases"][0]
    references = case["references"]
    predictions = case["predictions"]
    fields = case["fields"]

    exact = field_exact_match(references, predictions, fields)
    assert exact.value == pytest.approx(case["expectedExactMatch"]["value"])
    assert exact.n == case["expectedExactMatch"]["n"]

    scores = per_field_prf(references, predictions, fields)
    for field_name in fields:
        assert scores[field_name].precision.value == pytest.approx(
            case["expectedPrecision"][field_name]
        )
        assert scores[field_name].recall.value == pytest.approx(
            case["expectedRecall"][field_name]
        )
        assert scores[field_name].f1.value == pytest.approx(case["expectedF1"][field_name])
        field_scores = scores[field_name]
        for metric in (field_scores.precision, field_scores.recall, field_scores.f1):
            assert_ci_bounds(metric)

    accounting = field_accounting(references, predictions, fields)
    rules = " ".join(detail.rule or "" for detail in accounting.details)
    expected = case["expectedAccounting"]
    assert f"missing={expected['missing']}" in rules
    assert f"extra={expected['extra']}" in rules
    assert f"incorrect={expected['incorrect']}" in rules


def test_undefined_when_nothing_extracted() -> None:
    scores = per_field_prf([{"skills": []}], [{"skills": []}], ["skills"])
    assert scores["skills"].precision.value is None
    assert scores["skills"].precision.undefinedReason
    assert scores["skills"].recall.value is None
    assert scores["skills"].f1.value is None
