"""Report building, schema validation, and Markdown summary (T-015)."""

import json
from pathlib import Path
from typing import Any

from harness.metadata import build_metadata
from harness.report import MOCK_BANNER, build_report, validate_report, write_report
from harness.runner import load_dataset, run_strategy

from models.mock import MockProvider

EVALS_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = EVALS_ROOT / "fixtures" / "harness"
DATASET = FIXTURES / "dataset.jsonl"
SENTINEL = "SYNTHETIC_HARNESS_INPUT"


def _report() -> dict[str, Any]:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    fixtures: dict[str, dict[str, Any]] = json.loads(
        (FIXTURES / "mock_fixtures.json").read_text(encoding="utf-8")
    )
    provider = MockProvider(fixtures)
    runs = [
        run_strategy(strategy_id, dataset.records, provider)
        for strategy_id in ("A", "B", "C", "D", "E")
    ]
    metadata = build_metadata(dataset.identity, ("A", "B", "C", "D", "E"))
    return build_report(metadata, runs)


def test_report_validates_against_the_documented_schema() -> None:
    assert validate_report(_report()) == []


def test_report_schema_rejects_invalid_values() -> None:
    report = _report()
    report["provider"] = "ollama"
    assert validate_report(report)


def test_report_contains_the_mock_banner_and_no_record_text() -> None:
    report = _report()
    assert report["banner"] == MOCK_BANNER
    rendered = json.dumps(report)
    assert SENTINEL not in rendered
    assert "Fixture Person" not in rendered


def test_markdown_summary_is_written(tmp_path: Path) -> None:
    report = _report()
    json_path, markdown_path = write_report(report, tmp_path)

    assert json_path.name.startswith("EVAL-")
    assert json_path.name.endswith("-fast-ABCDE.json")
    markdown = markdown_path.read_text(encoding="utf-8")
    assert MOCK_BANNER in markdown
    assert "NOT RUN" in markdown
    assert "T-026 runtime wrapper not implemented" in markdown

    written: dict[str, Any] = json.loads(json_path.read_text(encoding="utf-8"))
    assert written["runId"] == report["runId"]
