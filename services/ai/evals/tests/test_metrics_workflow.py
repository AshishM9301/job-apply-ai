"""Workflow metrics against hand-computed fixtures."""

from collections.abc import Callable
from typing import Any

from evaluators.workflow import (
    WorkflowOutcome,
    budget_violation_count,
    completion_rate,
    retry_frequency,
    terminal_rate,
    tool_selection_accuracy,
)


def test_workflow_fixture(
    load_metric_fixture: Callable[[str], dict[str, Any]],
    assert_ci_bounds: Callable[[Any], None],
) -> None:
    fixture = load_metric_fixture("workflow.json")
    outcomes = [WorkflowOutcome(**item) for item in fixture["outcomes"]]
    expected = fixture["expected"]

    completion = completion_rate(outcomes)
    assert completion.value == expected["completionRate"]
    assert_ci_bounds(completion)
    assert retry_frequency(outcomes).value == expected["retryFrequency"]
    assert tool_selection_accuracy(outcomes).value == expected["toolSelectionAccuracy"]
    budget = budget_violation_count(outcomes)
    assert budget.value == expected["budgetViolationCount"]
    assert budget.ci is None  # counts carry no interval
    assert terminal_rate(outcomes).value == expected["terminalRate"]


def test_tool_accuracy_undefined_without_expectations() -> None:
    outcomes = [
        WorkflowOutcome(
            exampleId="w1",
            completed=True,
            retries=0,
            selectedTool="tool_a",
            expectedTool=None,
        )
    ]
    result = tool_selection_accuracy(outcomes)
    assert result.value is None
    assert result.undefinedReason
