"""Retrieval metrics against hand-computed fixtures."""

from collections.abc import Callable
from typing import Any

import pytest
from evaluators.retrieval import mrr, precision_at_k, rank_ids, recall_at_k


def test_retrieval_fixture_cases(
    load_metric_fixture: Callable[[str], dict[str, Any]],
    assert_ci_bounds: Callable[[Any], None],
) -> None:
    fixture = load_metric_fixture("retrieval.json")
    for case in fixture["cases"]:
        expected = case["expected"]
        if case["metric"] == "rank_ids":
            ranking = rank_ids(case["ids"], case["scores"])
            assert ranking == expected["ranking"], case["id"]
            continue
        if "error" in expected:
            with pytest.raises(ValueError, match="duplicate ranked ids"):
                recall_at_k(case["ranked"], case["relevant"], case.get("k", 1))
            continue
        if case["metric"] == "recall_at_k":
            result = recall_at_k(case["ranked"], case["relevant"], case.get("k", 1))
        elif case["metric"] == "precision_at_k":
            result = precision_at_k(case["ranked"], case["relevant"], case.get("k", 1))
        else:
            result = mrr(case["ranked"], case["relevant"])
        if expected["value"] is None:
            assert result.value is None, case["id"]
            assert result.undefinedReason == expected["undefinedReason"], case["id"]
        else:
            assert result.value == pytest.approx(expected["value"]), case["id"]
            assert_ci_bounds(result)
        assert result.n == expected["n"], case["id"]


def test_mrr_single_query_interval_is_degenerate() -> None:
    result = mrr(["x", "a"], ["a"])
    assert result.value == 0.5
    # One query has one score, so the seeded bootstrap interval has no spread.
    assert result.ci == (0.5, 0.5)


def test_k_must_be_positive() -> None:
    with pytest.raises(ValueError, match="k must be positive"):
        recall_at_k(["a"], ["a"], 0)
