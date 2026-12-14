"""Runner protocol for the workflow suite (T-013B)."""

from typing import Protocol

from suites.workflow.fake_runner import FakeWorkflowRunner, WorkflowResult
from suites.workflow.schema import WorkflowScenario


class WorkflowRunner(Protocol):
    """Executes one workflow scenario and returns its observed trace.

    T-026 will provide ``LangGraphWorkflowRunner`` implementing this same
    protocol against the real LangGraph runtime wrapper. It is not implemented
    here.
    """

    def run(self, scenario: WorkflowScenario) -> WorkflowResult: ...


__all__ = ["FakeWorkflowRunner", "WorkflowRunner", "WorkflowResult"]
