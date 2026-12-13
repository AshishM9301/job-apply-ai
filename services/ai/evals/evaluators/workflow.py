"""Workflow metrics (T-013A)."""

from collections.abc import Sequence
from dataclasses import dataclass

from evaluators.stats import wilson_interval
from evaluators.types import MetricDetail, MetricResult

TERMINAL_STATES = ("succeeded", "failed", "cancelled", "expired")


@dataclass(frozen=True)
class WorkflowOutcome:
    """Per-scenario workflow result."""

    exampleId: str
    completed: bool
    retries: int
    selectedTool: str | None
    expectedTool: str | None
    budgetViolated: bool = False
    terminalState: str | None = None


def _validate(outcomes: Sequence[WorkflowOutcome]) -> None:
    if not outcomes:
        raise ValueError("outcomes must not be empty")
    for item in outcomes:
        if item.retries < 0:
            raise ValueError("retries must not be negative")


def completion_rate(outcomes: Sequence[WorkflowOutcome]) -> MetricResult:
    """Share of scenarios that reached a successful completion."""
    _validate(outcomes)
    completed = sum(1 for item in outcomes if item.completed)
    return MetricResult(
        name="completion_rate",
        value=completed / len(outcomes),
        n=len(outcomes),
        ci=wilson_interval(completed, len(outcomes)),
        details=[
            MetricDetail(exampleId=item.exampleId, score=1.0 if item.completed else 0.0)
            for item in outcomes
        ],
    )


def retry_frequency(outcomes: Sequence[WorkflowOutcome]) -> MetricResult:
    """Mean retries per scenario (a rate, not a proportion)."""
    _validate(outcomes)
    total = sum(item.retries for item in outcomes)
    return MetricResult(
        name="retry_frequency",
        value=total / len(outcomes),
        n=len(outcomes),
        details=[
            MetricDetail(exampleId=item.exampleId, score=float(item.retries)) for item in outcomes
        ],
    )


def tool_selection_accuracy(outcomes: Sequence[WorkflowOutcome]) -> MetricResult:
    """Share of scenarios with an expected tool where the expected tool was chosen."""
    _validate(outcomes)
    relevant = [item for item in outcomes if item.expectedTool is not None]
    if not relevant:
        return MetricResult(
            name="tool_selection_accuracy",
            value=None,
            n=0,
            undefinedReason="no scenarios declare an expected tool",
        )
    correct = [item for item in relevant if item.selectedTool == item.expectedTool]
    return MetricResult(
        name="tool_selection_accuracy",
        value=len(correct) / len(relevant),
        n=len(relevant),
        ci=wilson_interval(len(correct), len(relevant)),
        details=[
            MetricDetail(
                exampleId=item.exampleId,
                score=1.0 if item.selectedTool == item.expectedTool else 0.0,
                rule="tool_selection",
            )
            for item in relevant
        ],
    )


def budget_violation_count(outcomes: Sequence[WorkflowOutcome]) -> MetricResult:
    """Blocking count of scenarios that exceeded a step, call, or time budget."""
    _validate(outcomes)
    offenders = [item.exampleId for item in outcomes if item.budgetViolated]
    return MetricResult(
        name="budget_violation_count",
        value=float(len(offenders)),
        n=len(outcomes),
        details=[
            MetricDetail(exampleId=item, score=1.0, rule="budget_violation") for item in offenders
        ],
    )


def terminal_rate(outcomes: Sequence[WorkflowOutcome]) -> MetricResult:
    """Share of scenarios that ended in a documented terminal state."""
    _validate(outcomes)
    terminal = sum(1 for item in outcomes if item.terminalState in TERMINAL_STATES)
    return MetricResult(
        name="terminal_rate",
        value=terminal / len(outcomes),
        n=len(outcomes),
        ci=wilson_interval(terminal, len(outcomes)),
        details=[
            MetricDetail(
                exampleId=item.exampleId,
                score=1.0 if item.terminalState in TERMINAL_STATES else 0.0,
                rule="terminal_state",
            )
            for item in outcomes
        ],
    )
