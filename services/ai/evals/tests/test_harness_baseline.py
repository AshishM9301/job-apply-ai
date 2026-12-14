"""Baseline comparison, tolerances, and CLI exit codes (T-015)."""

import json
from pathlib import Path
from typing import Any

from harness.baseline import build_baseline, compare_to_baseline, write_baseline
from harness.metadata import build_metadata
from harness.report import build_report
from harness.runner import StrategyRun, load_dataset, run_strategy
from runners.fast import main

from models.mock import MockProvider

EVALS_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = EVALS_ROOT / "fixtures" / "harness"
DATASET = FIXTURES / "dataset.jsonl"


def _report() -> dict[str, Any]:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    fixtures: dict[str, dict[str, Any]] = json.loads(
        (FIXTURES / "mock_fixtures.json").read_text(encoding="utf-8")
    )
    provider = MockProvider(fixtures)
    runs = [run_strategy("A", dataset.records, provider)]
    metadata = build_metadata(dataset.identity, ("A",))
    return build_report(metadata, runs)


def test_unchanged_baseline_is_within_tolerance() -> None:
    report = _report()
    baseline = build_baseline(report, "unit test")
    comparison = compare_to_baseline(report, baseline)

    assert comparison["withinTolerance"] is True
    for metrics in comparison["deltas"].values():
        for delta in metrics.values():
            assert delta["delta"] == 0


def test_mutated_metric_beyond_tolerance_fails() -> None:
    report = _report()
    baseline = build_baseline(report, "unit test")
    baseline["strategies"]["A"]["structured_validity"] = 0.0

    comparison = compare_to_baseline(report, baseline)
    assert comparison["withinTolerance"] is False
    assert (
        comparison["deltas"]["A"]["structured_validity"]["withinTolerance"] is False
    )


def test_dataset_mismatch_fails() -> None:
    report = _report()
    baseline = build_baseline(report, "unit test")
    baseline["dataset"]["sha256"] = "0" * 64

    assert compare_to_baseline(report, baseline)["withinTolerance"] is False


def test_update_baseline_requires_a_reason(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    code = main(
        [
            "--strategy",
            "A",
            "--dataset",
            str(DATASET),
            "--out",
            str(tmp_path / "out"),
            "--baseline",
            str(baseline),
            "--update-baseline",
        ]
    )
    assert code == 2
    assert not baseline.exists()


def test_update_baseline_records_the_reason(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline.json"
    code = main(
        [
            "--strategy",
            "A",
            "--dataset",
            str(DATASET),
            "--out",
            str(tmp_path / "out"),
            "--baseline",
            str(baseline),
            "--update-baseline",
            "--baseline-reason",
            "documented reason",
        ]
    )
    assert code == 0
    payload = json.loads(baseline.read_text(encoding="utf-8"))
    assert payload["reason"] == "documented reason"


def test_limit_records_full_and_evaluated_hashes(tmp_path: Path) -> None:
    out = tmp_path / "out"
    code = main(
        [
            "--strategy",
            "A",
            "--dataset",
            str(DATASET),
            "--limit",
            "2",
            "--out",
            str(out),
            "--json",
        ]
    )
    assert code == 0
    report_file = next(out.glob("*.json"))
    report = json.loads(report_file.read_text(encoding="utf-8"))
    dataset = report["dataset"]
    assert dataset["limit"] == 2
    assert dataset["records"] == 2
    assert dataset["sha256Full"] != dataset["sha256Evaluated"]
    assert dataset["sha256"] == dataset["sha256Full"]


def test_baseline_identity_uses_the_evaluated_hash(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert (
        main(
            [
                "--strategy",
                "A",
                "--dataset",
                str(DATASET),
                "--limit",
                "2",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    report: dict[str, Any] = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    baseline = build_baseline(report, "unit test")
    # A different full-file hash must not matter once the evaluated hash exists.
    baseline["dataset"]["sha256"] = "0" * 64
    baseline["dataset"]["sha256Full"] = "0" * 64
    assert compare_to_baseline(report, baseline)["withinTolerance"] is True


def test_cli_pass_exit_zero(tmp_path: Path, capsys: Any) -> None:
    code = main(
        ["--strategy", "A", "--dataset", str(DATASET), "--out", str(tmp_path / "out"), "--json"]
    )
    assert code == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["ok"] is True
    assert summary["strategies"] == {"A": "ok"}


def test_cli_regression_gate(tmp_path: Path) -> None:
    out = tmp_path / "out"
    baseline = tmp_path / "baseline.json"
    base_args = [
        "--strategy",
        "A",
        "--dataset",
        str(DATASET),
        "--out",
        str(out),
        "--baseline",
        str(baseline),
    ]

    assert main(base_args + ["--update-baseline", "--baseline-reason", "unit test"]) == 0
    assert main(base_args + ["--ci"]) == 0

    payload = json.loads(baseline.read_text(encoding="utf-8"))
    payload["strategies"]["A"]["completion_rate"] = 0.0
    write_baseline(baseline, payload)

    assert main(base_args + ["--ci"]) == 1
    # Without --ci a regression is reported but not fatal.
    assert main(base_args) == 0


def test_cli_invalid_arguments_exit_two(tmp_path: Path) -> None:
    assert main(["--dataset", str(DATASET), "--out", str(tmp_path)]) == 2
    assert main(["--strategy", "A", "--out", str(tmp_path)]) == 2
    assert (
        main(
            ["--strategy", "A", "--dataset", str(DATASET), "--limit", "0", "--out", str(tmp_path)]
        )
        == 2
    )
    assert (
        main(["--strategy", "Z", "--dataset", str(DATASET), "--out", str(tmp_path)]) == 2
    )


def test_cli_invalid_dataset_exit_one(tmp_path: Path) -> None:
    bad = tmp_path / "bad.jsonl"
    bad.write_text("nope", encoding="utf-8")
    assert main(["--strategy", "A", "--dataset", str(bad), "--out", str(tmp_path)]) == 1


def test_cli_failed_run_exit_one(tmp_path: Path, monkeypatch: Any) -> None:
    failed = StrategyRun(
        strategyId="A",
        status="failed",
        n=1,
        metrics={},
        tokens={"input": 0, "output": 0, "total": 0},
        calls=0,
        retries=0,
        latencyP50Ms=None,
        latencyP95Ms=None,
        failedRecordIds=["hf_dev_0001"],
    )
    monkeypatch.setattr("runners.fast.run_strategy", lambda *args, **kwargs: failed)
    assert (
        main(["--strategy", "A", "--dataset", str(DATASET), "--out", str(tmp_path / "out")]) == 1
    )


def test_cli_placeholders_only_exit_zero(tmp_path: Path) -> None:
    code = main(
        ["--strategy", "D", "--strategy", "E", "--dataset", str(DATASET), "--out", str(tmp_path)]
    )
    assert code == 0
