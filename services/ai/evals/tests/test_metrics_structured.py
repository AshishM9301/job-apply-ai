"""Structured-output metrics against hand-computed fixtures."""

from collections.abc import Callable
from typing import Any

from evaluators.structured import (
    StructuredOutcome,
    invalid_accepted_count,
    post_repair_validity,
    structured_output_validity,
)


def test_structured_fixture(
    load_metric_fixture: Callable[[str], dict[str, Any]],
    assert_ci_bounds: Callable[[Any], None],
) -> None:
    fixture = load_metric_fixture("structured.json")
    outcomes = [StructuredOutcome(**item) for item in fixture["outcomes"]]
    expected = fixture["expected"]

    validity = structured_output_validity(outcomes)
    assert validity.value == expected["validity"]
    assert_ci_bounds(validity)
    assert post_repair_validity(outcomes).value == expected["postRepairValidity"]
    accepted = invalid_accepted_count(outcomes)
    assert accepted.value == expected["invalidAccepted"]
    assert accepted.ci is None  # counts carry no interval


def test_empty_outcomes_are_undefined_not_errors() -> None:
    result = structured_output_validity([])
    assert result.value is None
    assert result.undefinedReason
