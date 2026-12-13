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
) -> None:
    fixture = load_metric_fixture("structured.json")
    outcomes = [StructuredOutcome(**item) for item in fixture["outcomes"]]
    expected = fixture["expected"]

    assert structured_output_validity(outcomes).value == expected["validity"]
    assert post_repair_validity(outcomes).value == expected["postRepairValidity"]
    assert invalid_accepted_count(outcomes).value == expected["invalidAccepted"]
