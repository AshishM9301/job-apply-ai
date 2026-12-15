"""Deterministic tests for the end-to-end AI evaluation suite (T-013C/T-013C1)."""

import ast
import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from suites.e2e import registry as tool_registry
from suites.e2e.fake_tool import (
    FakeToolAdapter,
    MalformedAdapter,
    RaisingAdapter,
    TimeoutAdapter,
)
from suites.e2e.registry import get, registered
from suites.e2e.report import build_report, validate_report
from suites.e2e.run import main
from suites.e2e.runner import ScenarioCase, run_scenarios
from suites.e2e.schema import RawScenario
from suites.e2e.scoring import aggregate, score_case
from suites.e2e.types import (
    DuplicateToolError,
    ToolRun,
    UnknownToolError,
    Usage,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "e2e"
PROMPT_LOCK = Path(__file__).resolve().parents[2] / "src" / "prompts" / "registry.lock.json"
BASE = json.loads((FIXTURES / "e2e_resume_001.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _restore_registry() -> Iterator[None]:
    saved = tool_registry.snapshot()
    yield
    tool_registry.restore(saved)


def scenario(**overrides: Any) -> RawScenario:
    payload = json.loads(json.dumps(BASE))
    payload.update(overrides)
    return RawScenario.model_validate(payload)


def test_raw_input_integrity() -> None:
    assert scenario().input.resume_text is not None
    with pytest.raises(ValidationError):
        RawScenario.model_validate(
            {**BASE, "input": {"resume_text": "SYNTHETIC_RESUME", "profile": "x"}}
        )
    with pytest.raises(ValidationError):
        RawScenario.model_validate({**BASE, "input": {"resume_text": "real resume"}})
    with pytest.raises(ValidationError):
        RawScenario.model_validate({**BASE, "extra_field": "SYNTHETIC_X"})
    with pytest.raises(ValidationError):
        RawScenario.model_validate({**BASE, "input": {}})
    with pytest.raises(ValidationError):
        RawScenario.model_validate({**BASE, "tool": "unknown_tool"})


def test_registry_duplicate_and_unknown() -> None:
    assert "resume_analyzer" in registered()
    with pytest.raises(DuplicateToolError):
        tool_registry.register(FakeToolAdapter("resume_analyzer"))


def test_tool_must_be_registered() -> None:
    tool_registry.replace_for_tests([FakeToolAdapter("jd_analyzer")])
    with pytest.raises(ValidationError):
        RawScenario.model_validate(BASE)


def test_runner_success_and_failure_containment() -> None:
    good = scenario()
    cases = run_scenarios([good])
    assert cases[0].status == "passed"
    assert cases[0].failures == ()

    tool_registry.replace_for_tests([RaisingAdapter("resume_analyzer")])
    raising = run_scenarios([good])
    assert raising[0].status == "failed"
    assert raising[0].failures == ("E_ADAPTER_ERROR",)
    assert "SENTINEL" not in str(raising[0])

    tool_registry.replace_for_tests([TimeoutAdapter("resume_analyzer")])
    timeout = run_scenarios([scenario(limits={"deadlineMs": 1, "maxOutputTokens": 64})])
    assert timeout[0].status == "failed"
    assert timeout[0].failures == ("E_DEADLINE",)

    tool_registry.replace_for_tests([MalformedAdapter("resume_analyzer")])
    malformed = run_scenarios([good])
    assert malformed[0].status == "passed"
    assert score_case(good, malformed[0]).task_success is False

    mixed = run_scenarios([scenario(id="e2e_a"), scenario(id="e2e_b")])
    assert len(mixed) == 2


def test_scoring_hand_computed_and_uncertainty() -> None:
    good = scenario()
    case = run_scenarios([good])[0]
    scores = score_case(good, case)
    assert scores.task_success is True
    assert scores.evidence_coverage is True
    assert scores.unsupported_claims is True
    assert scores.length_ok is True
    assert scores.forbidden_absent is True
    assert scores.passed is True

    short = scenario(expected={**BASE["expected"], "maxOutputLength": 1})
    case = run_scenarios([short])[0]
    assert score_case(short, case).length_ok is False

    forbidden = scenario(
        expected={**BASE["expected"], "forbiddenSubstrings": ["SYNTHETIC_SUMMARY_VALUE"]}
    )
    case = run_scenarios([forbidden])[0]
    assert score_case(forbidden, case).forbidden_absent is False

    agg = aggregate([scores])
    assert agg["task_success"]["value"] == 1.0
    assert agg["task_success"]["n"] == 1
    assert agg["task_success"]["ci"] is not None
    undefined = aggregate([])
    assert undefined["task_success"]["value"] is None
    assert undefined["task_success"]["undefinedReason"]
    assert undefined["cost"]["value"] == 0.0


def test_report_schema_and_mock_labelling(tmp_path: Path) -> None:
    scenarios = [
        RawScenario.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(FIXTURES.glob("*.json"))
    ]
    cases = run_scenarios(scenarios)
    scores = [score_case(item, case) for item, case in zip(scenarios, cases, strict=True)]
    report = build_report(
        dataset_id="e2e_harness",
        dataset_version="0.1.0",
        split="mixed",
        dataset_sha256="a" * 64,
        prompt_entries=json.loads(PROMPT_LOCK.read_text(encoding="utf-8")),
        cases=cases,
        scores=scores,
        generated_at="2026-12-15T00:00:00Z",
    )
    assert validate_report(report) == []
    assert report["mode"] == "mock"
    assert report["model"] is None
    assert report["evidenceClass"] == "harness"
    assert report["notRun"] == ["real_model_e2e"]
    assert report["totals"]["cases"] == len(scenarios)
    serialized = json.dumps(report, sort_keys=True)
    assert "SYNTHETIC_RESUME_WITH_INJECTION" not in serialized
    assert "SYNTHETIC_SUMMARY_VALUE" not in serialized

    real = dict(report)
    real["mode"] = "real"
    real["evidenceClass"] = "model"
    assert validate_report(real)


def test_cli_exit_codes_and_no_network(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def blocked(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("network attempted")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    assert main(["--scenarios", str(FIXTURES), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["totals"]["cases"] >= 5

    assert main(["--scenarios", str(FIXTURES), "--require-real-model", "--json"]) == 1
    not_run = json.loads(capsys.readouterr().out)
    assert not_run["notRun"] == ["real_model_e2e"]

    assert main(["--scenarios", str(FIXTURES / "missing")]) == 2
    capsys.readouterr()


def test_cli_failing_scenario_exit_one(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    payload = json.loads(json.dumps(BASE))
    payload["expected"]["forbiddenSubstrings"] = ["SYNTHETIC_SUMMARY_VALUE"]
    (tmp_path / "bad.json").write_text(json.dumps(payload), encoding="utf-8")
    assert main(["--scenarios", str(tmp_path)]) == 1
    assert "passed=False" in capsys.readouterr().out


def test_no_browser_tooling_import() -> None:
    root = Path(__file__).resolve().parents[1] / "suites" / "e2e"
    for path in sorted(root.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all("playwright" not in alias.name for alias in node.names)
            if isinstance(node, ast.ImportFrom) and node.module:
                assert "playwright" not in node.module


CANARY = "CANARY_REAL_RESUME_VALUE"
SENTINEL_ADAPTER_TEXT = "SENTINEL_ADAPTER_TEXT_DO_NOT_PROPAGATE"


def test_invalid_scenario_leaks_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    payload = json.loads(json.dumps(BASE))
    payload["input"]["resume_text"] = f"{CANARY} not synthetic"
    (tmp_path / "bad.json").write_text(json.dumps(payload), encoding="utf-8")
    assert main(["--scenarios", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert CANARY not in combined
    assert "Traceback" not in combined
    assert "input_value" not in combined
    assert str(tmp_path) not in combined
    assert "bad.json" not in combined
    assert "E_INVALID_SCENARIO_CORPUS" in combined


def test_malformed_json_leaks_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "broken.json").write_text('\ufeff{"id": "e2e_broken"', encoding="utf-8")
    assert main(["--scenarios", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert "Traceback" not in combined
    assert "input_value" not in combined
    assert "broken.json" not in combined
    assert "E_INVALID_SCENARIO_CORPUS" in combined


def test_duplicate_ids_rejected_without_payload(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = json.loads(json.dumps(BASE))
    first["input"]["resume_text"] = "SYNTHETIC_CANARY_DUPLICATE_VALUE"
    second = json.loads(json.dumps(first))
    (tmp_path / "a.json").write_text(json.dumps(first), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(second), encoding="utf-8")
    assert main(["--scenarios", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert "E_DUPLICATE_SCENARIO_ID" in combined
    assert "CANARY_DUPLICATE_VALUE" not in combined
    assert "a.json" not in combined and "b.json" not in combined


def test_containment_after_raising_adapter() -> None:
    tool_registry.replace_for_tests(
        [RaisingAdapter("resume_analyzer"), FakeToolAdapter("jd_analyzer")]
    )
    good = scenario(id="e2e_good", tool="jd_analyzer")
    cases = run_scenarios([scenario(id="e2e_bad"), good])
    assert [case.status for case in cases] == ["failed", "passed"]
    assert [case.failures for case in cases] == [("E_ADAPTER_ERROR",), ()]
    assert SENTINEL_ADAPTER_TEXT not in str(cases)


def test_unregistered_tool_raises_typed_error() -> None:
    with pytest.raises(UnknownToolError):
        get("no_such_tool")


def test_unsupported_claim_without_evidence_is_flagged() -> None:
    target = scenario()
    run = ToolRun(
        output={
            "claims": [
                {
                    "id": "claim_0",
                    "text": "SYNTHETIC_CLAIM",
                    "status": "supported",
                    "evidenceIds": [],
                }
            ]
        },
        evidence=[],
        usage=Usage(),
        latency_ms=1.0,
        model=None,
        mode="mock",
        failures=[],
    )
    case = ScenarioCase(target.id, "passed", target.tool.value, run, ())
    assert score_case(target, case).unsupported_claims is False


def test_report_schema_rejects_missing_identity_blocks() -> None:
    scenarios = [
        RawScenario.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(FIXTURES.glob("*.json"))
    ]
    cases = run_scenarios(scenarios)
    scores = [score_case(item, case) for item, case in zip(scenarios, cases, strict=True)]
    valid = build_report(
        dataset_id="e2e_harness",
        dataset_version="0.1.0",
        split="mixed",
        dataset_sha256="a" * 64,
        prompt_entries=json.loads(PROMPT_LOCK.read_text(encoding="utf-8")),
        cases=cases,
        scores=scores,
        generated_at="2026-12-15T00:00:00Z",
    )
    assert validate_report(valid) == []
    no_dataset = {**valid, "dataset": {}}
    no_prompts = {**valid, "promptRegistry": {}}
    assert validate_report(no_dataset)
    assert validate_report(no_prompts)


def test_tool_run_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError):
        ToolRun({}, [], Usage(), 1.0, None, "invalid", [])  # type: ignore[arg-type]

