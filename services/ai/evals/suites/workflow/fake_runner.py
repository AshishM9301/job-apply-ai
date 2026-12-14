"""Deterministic in-memory workflow runner (T-013B).

No LangGraph, model, network, or Redis: the graph is executed by this class
with an injectable clock and cancellation token. Every terminal outcome runs
the cleanup hook; a HITL pause does not.
"""

import time
from dataclasses import dataclass

from suites.workflow.assertions import evaluate
from suites.workflow.schema import NodeBehavior, WorkflowScenario
from suites.workflow.store import EphemeralStore


@dataclass
class FakeClock:
    """Injectable monotonic clock in milliseconds."""

    now_ms: int = 0

    def advance(self, milliseconds: int) -> None:
        self.now_ms += milliseconds


@dataclass
class CancellationToken:
    """Injectable cancellation flag."""

    requested: bool = False

    def cancel(self) -> None:
        self.requested = True


@dataclass
class WorkflowResult:
    """Observed trace plus assertion outcome. IDs, counts, and rules only."""

    scenarioId: str
    terminalState: str
    visited: list[str]
    transitions: list[tuple[str, str]]
    jobStates: list[str]
    counts: dict[str, int]
    failureReason: str | None
    storageKeys: list[str]
    failures: list[str]
    passed: bool
    durationMs: float


class FakeWorkflowRunner:
    """Executes one scenario; call ``resume`` after a HITL pause."""

    def __init__(
        self,
        *,
        clock: FakeClock | None = None,
        cancellation: CancellationToken | None = None,
    ) -> None:
        self.clock = clock if clock is not None else FakeClock()
        self.cancellation = cancellation if cancellation is not None else CancellationToken()
        self._scenario: WorkflowScenario | None = None
        self.store = EphemeralStore()
        self._visited: list[str] = []
        self._transitions: list[tuple[str, str]] = []
        self._job_states: list[str] = []
        self._llm_calls = 0
        self._tool_calls = 0
        self._retries = 0
        self._retries_by_node: dict[str, int] = {}
        self._pauses = 0
        self._violations: list[str] = []
        self._behavior_index: dict[str, int] = {}
        self._current = ""
        self._terminal: str | None = None
        self._failure: str | None = None
        self._paused = False
        self._pending_behavior: NodeBehavior | None = None
        self._started = 0.0
        self._clock_start = 0

    def run(self, scenario: WorkflowScenario) -> WorkflowResult:
        self._scenario = scenario
        self.store = EphemeralStore()
        self.store.seed_job()
        self._visited = []
        self._transitions = []
        self._job_states = ["queued"]
        self._llm_calls = 0
        self._tool_calls = 0
        self._retries = 0
        self._retries_by_node = {}
        self._pauses = 0
        self._violations = []
        self._behavior_index = {}
        self._current = scenario.graph.entry
        self._terminal = None
        self._failure = None
        self._paused = False
        self._pending_behavior = None
        self._started = time.perf_counter()
        self._clock_start = self.clock.now_ms
        if scenario.cancelAt == "before_first_node":
            self.cancellation.cancel()
        return self._drive(resume_value=None)

    def resume(self, value: str) -> WorkflowResult:
        """Continue a paused run; only valid with an explicit resume value."""
        if not self._paused:
            raise ValueError("runner is not paused")
        self._paused = False
        return self._drive(resume_value=value)

    def _drive(self, resume_value: str | None) -> WorkflowResult:
        scenario = self._scenario
        if scenario is None:
            raise ValueError("run a scenario first")
        limits = scenario.limits
        edges = {tuple(edge) for edge in scenario.graph.edges}

        if self.cancellation.requested:
            return self._finish("cancelled", "E_CANCELLED")
        if self._job_states[-1] == "queued":
            self._job_states.append("running")

        while True:
            if self.clock.now_ms - self._clock_start >= limits.deadlineMs:
                return self._finish("failed", "E_DEADLINE")
            if self.cancellation.requested:
                return self._finish("cancelled", "E_CANCELLED")

            node = self._current
            if node == "end":
                return self._finish("succeeded", None)

            if scenario.cancelAt == f"before_node:{node}":
                self.cancellation.cancel()
            if self.cancellation.requested:
                return self._finish("cancelled", "E_CANCELLED")

            if len(self._visited) >= limits.maxSteps:
                return self._finish("failed", "E_STEP_LIMIT")

            behavior: NodeBehavior
            if resume_value is not None and self._pending_behavior is not None:
                behavior = self._pending_behavior
                self._pending_behavior = None
                resume_value = None
            else:
                candidate = self._next_behavior(node, scenario)
                if candidate is None:
                    self._violations.append("missing_node_behavior")
                    return self._finish("failed", "E_NODE_ERROR")
                behavior = candidate
                self._visited.append(node)
                if scenario.cancelAt == f"during_node:{node}":
                    self.cancellation.cancel()
                if self.cancellation.requested:
                    return self._finish("cancelled", "E_CANCELLED")

                self._llm_calls += behavior.llmCalls
                self._tool_calls += behavior.toolCalls
                self.clock.advance(behavior.advanceClockMs)

                if self._llm_calls > limits.maxLlmCalls:
                    return self._finish("failed", "E_LLM_CALL_LIMIT")
                if self._tool_calls > limits.maxToolCalls:
                    return self._finish("failed", "E_TOOL_CALL_LIMIT")

                if behavior.interrupt:
                    self._pauses += 1
                    self._pending_behavior = behavior
                    self._paused = True
                    return self._result([], passed=False)

            if behavior.fault is not None:
                if behavior.fault == "timeout":
                    used = self._retries_by_node.get(node, 0)
                    if used < limits.maxRetries:
                        self._retries_by_node[node] = used + 1
                        self._retries += 1
                        continue
                return self._finish("failed", "E_NODE_ERROR")

            if scenario.cancelAt == f"after_node:{node}":
                self.cancellation.cancel()
            if self.cancellation.requested:
                return self._finish("cancelled", "E_CANCELLED")

            target = behavior.next
            if (node, target) not in edges:
                self._violations.append("invalid_transition")
                return self._finish("failed", "E_INVALID_TRANSITION")
            self._transitions.append((node, target))
            self._current = target

    def _next_behavior(self, node: str, scenario: WorkflowScenario) -> NodeBehavior | None:
        entries = scenario.nodeBehavior.get(node)
        if entries:
            index = self._behavior_index.get(node, 0)
            behavior = entries[min(index, len(entries) - 1)]
            self._behavior_index[node] = index + 1
            return behavior
        outgoing = [right for left, right in scenario.graph.edges if left == node]
        if len(outgoing) == 1:
            return NodeBehavior(next=outgoing[0])
        return None

    def _counts(self) -> dict[str, int]:
        return {
            "steps": len(self._visited),
            "llmCalls": self._llm_calls,
            "toolCalls": self._tool_calls,
            "retries": self._retries,
            "pauses": self._pauses,
        }

    def _finish(self, terminal: str, failure: str | None) -> WorkflowResult:
        self._terminal = terminal
        self._failure = failure
        self._job_states.append(terminal)
        self.store.cleanup_at_terminal()
        scenario = self._scenario
        if scenario is None:
            raise ValueError("run a scenario first")
        failures = list(self._violations)
        failures.extend(
            evaluate(
                scenario=scenario,
                terminal_state=terminal,
                visited=self._visited,
                transitions=self._transitions,
                job_states=self._job_states,
                counts=self._counts(),
                failure_reason=failure,
                store=self.store,
            )
        )
        unique = list(dict.fromkeys(failures))
        return self._result(unique, passed=not unique)

    def _result(self, failures: list[str], passed: bool) -> WorkflowResult:
        scenario = self._scenario
        return WorkflowResult(
            scenarioId=scenario.scenarioId if scenario is not None else "",
            terminalState=self._terminal if self._terminal is not None else "awaiting_input",
            visited=list(self._visited),
            transitions=list(self._transitions),
            jobStates=list(self._job_states),
            counts=self._counts(),
            failureReason=self._failure,
            storageKeys=self.store.keys(),
            failures=failures,
            passed=passed,
            durationMs=(time.perf_counter() - self._started) * 1000,
        )
