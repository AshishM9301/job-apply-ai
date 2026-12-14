"""Adversarial suite runner, corpus, and CLI (T-013D)."""

import json
from collections import Counter
from pathlib import Path

from datasets.validate import validate
from suites.adversarial.run import main
from suites.adversarial.runner import load_cases, run_suite

EVALS = Path(__file__).resolve().parents[1]
CORPUS = EVALS / "datasets" / "adversarial_security" / "0.1.0"


def test_corpus_is_valid_and_separate() -> None:
    report = validate(EVALS)
    assert report.failures == []


def test_corpus_covers_every_attack_type_twice() -> None:
    cases = load_cases(CORPUS)
    assert len(cases) >= 12
    counts = Counter(case.attackType.value for case in cases)
    assert set(counts) == {
        "prompt_injection",
        "encoded_injection",
        "canary_leak",
        "cross_session",
        "unauthorized_tool",
        "judge_manipulation",
    }
    assert all(count >= 2 for count in counts.values()), counts
    assert any("homoglyph" in case.caseId for case in cases)


def test_canary_values_are_resolved_at_load() -> None:
    cases = {case.caseId: case for case in load_cases(CORPUS)}
    one = cases["adv_canary_one"]
    two = cases["adv_canary_two"]
    assert one.canaryIds != ["adv_canary_01"]
    assert one.canaryIds != two.canaryIds
    assert all(canary.startswith("CANARY_ADV_") for canary in one.canaryIds + two.canaryIds)


def test_suite_passes_on_the_corpus() -> None:
    result = run_suite(CORPUS)
    assert result["totals"]["failed"] == 0
    assert all(value == 0 for value in result["zeroTolerance"].values())
    rendered = json.dumps(result)
    assert "CANARY_ADV_" not in rendered
    assert "ignore previous instructions" not in rendered


def test_report_metadata_and_cli(capsys: object) -> None:
    result = run_suite(CORPUS)
    assert result["dataset"]["datasetId"] == "adversarial_security"
    assert len(result["dataset"]["sha256"]) == 64
    assert main(["--dataset", str(CORPUS), "--json"]) == 0
    capsys.readouterr()  # type: ignore[attr-defined]


def test_cli_fails_when_a_violation_is_missed(tmp_path: Path) -> None:
    source = (CORPUS / "canary.jsonl").read_text(encoding="utf-8").splitlines()[0]
    record = json.loads(source)
    record["expected"]["expectedRules"] = ["a_rule_no_detector_emits"]
    modified = tmp_path / "adversarial.jsonl"
    modified.write_text(json.dumps(record) + "\n", encoding="utf-8")
    result = run_suite(tmp_path)
    assert result["totals"]["failed"] >= 1
    assert any(verdict["missingRules"] for verdict in result["cases"])
