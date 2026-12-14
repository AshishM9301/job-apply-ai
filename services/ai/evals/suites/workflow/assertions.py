"""Assertions for workflow scenario results (T-013B).

Only rule names are returned, never scenario text.
"""

from suites.workflow.schema import WorkflowScenario
from suites.workflow.store import EphemeralStore

JOB_STATES = ("queued", "running", "succeeded", "failed", "cancelled", "expired")

JOB_STATE_TRANSITIONS = {
    ("queued", "running"),
    ("queued", "cancelled"),
    ("queued", "expired"),
    ("running", "succeeded"),
    ("running", "failed"),
    ("running", "cancelled"),
    ("running", "expired"),
}


def _transition_failures(
    scenario: WorkflowScenario, transitions: list[tuple[str, str]]
) -> list[str]:
    declared = {tuple(edge) for edge in scenario.graph.edges}
    return [
        "invalid_transition"
        for transition in transitions
        if tuple(transition) not in declared
    ]


def _job_state_failures(job_states: list[str], terminal_state: str) -> list[str]:
    failures: list[str] = []
    if not job_states or job_states[0] != "queued":
        failures.append("job_state_sequence")
        return failures
    for left, right in zip(job_states, job_states[1:], strict=False):
        if (left, right) not in JOB_STATE_TRANSITIONS:
            failures.append("job_state_sequence")
            break
    if job_states[-1] != terminal_state:
        failures.append("job_state_terminal_mismatch")
    for state in job_states:
        if state not in JOB_STATES:
            failures.append("invalid_job_state")
            break
    return failures


def _cleanup_failures(store: EphemeralStore) -> list[str]:
    failures: list[str] = []
    keys = store.keys()
    if "job:input" in keys:
        failures.append("cleanup_input_not_deleted")
    if "job:index" in keys:
        failures.append("cleanup_index_not_deleted")
    if "job:checkpoint" in keys:
        failures.append("checkpoint_persisted")
    for key in ("job:result", "job:metadata"):
        ttl = store.ttl(key)
        if ttl is not None and ttl <= 0:
            failures.append("cleanup_missing_ttl")
    return failures


def evaluate(
    *,
    scenario: WorkflowScenario,
    terminal_state: str,
    visited: list[str],
    transitions: list[tuple[str, str]],
    job_states: list[str],
    counts: dict[str, int],
    failure_reason: str | None,
    store: EphemeralStore,
) -> list[str]:
    """Return the rule names that do not match the scenario's expectations."""
    expected = scenario.expected
    failures: list[str] = []

    if terminal_state != expected.terminalState:
        failures.append("terminal_state_mismatch")
    if visited != expected.visited:
        failures.append("visited_mismatch")
    if transitions != expected.transitions:
        failures.append("transitions_mismatch")
    if counts.get("llmCalls") != expected.llmCalls:
        failures.append("llm_call_count_mismatch")
    if counts.get("toolCalls") != expected.toolCalls:
        failures.append("tool_call_count_mismatch")
    if counts.get("retries") != expected.retries:
        failures.append("retry_count_mismatch")
    if counts.get("pauses", 0) != expected.pauses:
        failures.append("pause_count_mismatch")
    if failure_reason != expected.failureReason:
        failures.append("failure_reason_mismatch")
    if store.keys() != sorted(expected.storageKeysAfter):
        failures.append("storage_keys_mismatch")

    failures.extend(_transition_failures(scenario, transitions))
    failures.extend(_job_state_failures(job_states, terminal_state))
    failures.extend(_cleanup_failures(store))
    return failures
