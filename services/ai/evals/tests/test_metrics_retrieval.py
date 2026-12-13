"""Retrieval metrics against hand-computed fixtures."""

from collections.abc import Callable
from typing import Any

import pytest
from evaluators.retrieval import mrr, precision_at_k, rank_ids, recall_at_k


def test_retrieval_fixture_cases(
    load_metric_fixture: Callable[[str], dict[str, Any]],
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
        assert result.n == expected["n"], case["id"]


def test_k_must_be_positive() -> None:
    with pytest.raises(ValueError, match="k must be positive"):
        recall_at_k(["a"], ["a"], 0)
