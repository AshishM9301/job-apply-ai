"""Workflow evaluation suite tests (T-013B)."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from suites.workflow.fake_runner import FakeWorkflowRunner, WorkflowResult
from suites.workflow.run import execute, load_scenarios, main
from suites.workflow.schema import WorkflowScenario

EVALS_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = EVALS_ROOT / "fixtures" / "workflow"
SENTINEL = "SYNTHETIC_INPUT_SENTINEL"

SCENARIOS = load_scenarios(FIXTURES)


def _result(scenario: WorkflowScenario) -> WorkflowResult:
    return execute(scenario)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[item.scenarioId for item in SCENARIOS])
def test_scenario_meets_expectation(scenario: WorkflowScenario) -> None:
    result = _result(scenario)
    if "negative" in scenario.tags:
        assert result.passed is False
    else:
        assert result.passed is True, result.failures


def test_required_scenarios_exist() -> None:
    ids = {scenario.scenarioId for scenario in SCENARIOS}
    required = {
        "wf_success_simple",
        "wf_conditional_routing",
        "wf_retry_then_success",
        "wf_retry_exhausted",
        "wf_node_error",
        "wf_step_limit",
        "wf_llm_call_limit",
        "wf_tool_call_limit",
        "wf_deadline",
        "wf_cancel_before_first_node",
        "wf_cancel_before_node",
        "wf_cancel_during_node",
        "wf_cancel_after_node",
        "wf_hitl_pause_resume",
        "wf_invalid_transition",
        "wf_wrong_expected",
    }
    assert required <= ids


def test_invalid_transition_fails_with_transition_rule() -> None:
    scenario = next(item for item in SCENARIOS if item.scenarioId == "wf_invalid_transition")
    result = _result(scenario)
    assert result.failures == ["invalid_transition"]
    assert result.terminalState == "failed"
    assert result.failureReason == "E_INVALID_TRANSITION"


def test_wrong_expected_fails_with_mismatch_rule() -> None:
    scenario = next(item for item in SCENARIOS if item.scenarioId == "wf_wrong_expected")
    result = _result(scenario)
    assert result.failures == ["visited_mismatch"]


def test_runner_is_deterministic() -> None:
    scenario = next(item for item in SCENARIOS if item.scenarioId == "wf_conditional_routing")
    first = _result(scenario)
    second = _result(scenario)
    assert first.visited == second.visited
    assert first.transitions == second.transitions
    assert first.counts == second.counts
    assert first.terminalState == second.terminalState


def test_results_never_contain_input_payload() -> None:
    for scenario in SCENARIOS:
        result = _result(scenario)
        rendered = json.dumps(
            {
                "scenarioId": result.scenarioId,
                "terminalState": result.terminalState,
                "visited": result.visited,
                "transitions": result.transitions,
                "jobStates": result.jobStates,
                "counts": result.counts,
                "failureReason": result.failureReason,
                "storageKeys": result.storageKeys,
                "failures": result.failures,
            }
        )
        assert SENTINEL not in rendered
        assert scenario.input.text not in rendered


def test_hitl_cleans_up_only_at_the_end() -> None:
    scenario = next(item for item in SCENARIOS if item.scenarioId == "wf_hitl_pause_resume")
    runner = FakeWorkflowRunner()

    paused = runner.run(scenario)
    assert paused.terminalState == "awaiting_input"
    assert "job:input" in runner.store
    assert "job:result" in runner.store

    final = runner.resume("SYNTHETIC_USER_ANSWER")
    assert final.terminalState == "succeeded"
    assert final.counts["pauses"] == 1
    assert final.passed is True, final.failures
    assert "job:input" not in runner.store
    assert "job:index" not in runner.store
    result_ttl = runner.store.ttl("job:result")
    metadata_ttl = runner.store.ttl("job:metadata")
    assert result_ttl is not None and result_ttl > 0
    assert metadata_ttl is not None and metadata_ttl > 0
    assert "job:checkpoint" not in runner.store


def test_resume_requires_a_pause() -> None:
    runner = FakeWorkflowRunner()
    with pytest.raises(ValueError, match="not paused"):
        runner.resume("too early")


def test_invalid_scenario_is_rejected() -> None:
    source = (FIXTURES / "wf_success_simple.json").read_text(encoding="utf-8")

    payload: dict[str, Any] = json.loads(source)
    payload["graph"]["entry"] = "nowhere"
    with pytest.raises(ValidationError, match="entry must be a declared node"):
        WorkflowScenario.model_validate(payload)

    payload = json.loads(source)
    payload["input"]["text"] = "real-looking user data"
    with pytest.raises(ValidationError, match="SYNTHETIC_"):
        WorkflowScenario.model_validate(payload)


def test_cli_exits_zero_on_corpus(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--scenarios", str(FIXTURES), "--json"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["ok"] is True
    assert summary["total"] == len(SCENARIOS)


def test_cli_exits_one_when_a_scenario_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = json.loads((FIXTURES / "wf_wrong_expected.json").read_text(encoding="utf-8"))
    payload["tags"] = ["fault"]
    (tmp_path / "wf_wrong_expected.json").write_text(json.dumps(payload), encoding="utf-8")

    assert main(["--scenarios", str(tmp_path), "--json"]) == 1
    capsys.readouterr()
