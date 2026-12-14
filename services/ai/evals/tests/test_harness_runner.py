"""Dataset loading and strategy aggregation (T-015)."""

import asyncio
import json
import socket
from pathlib import Path
from typing import Any

import pytest
from harness.errors import DatasetError
from harness.runner import load_dataset, percentile, run_strategy
from harness.strategies import create_strategy

from models.mock import MockProvider

EVALS_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = EVALS_ROOT / "fixtures" / "harness"
DATASET = FIXTURES / "dataset.jsonl"


def provider() -> MockProvider:
    fixtures: dict[str, dict[str, Any]] = json.loads(
        (FIXTURES / "mock_fixtures.json").read_text(encoding="utf-8")
    )
    return MockProvider(fixtures)


def test_runs_are_deterministic() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    first = run_strategy("B", dataset.records, provider())
    second = run_strategy("B", dataset.records, provider())
    assert first.metrics == second.metrics
    assert first.tokens == second.tokens
    assert first.calls == second.calls
    assert first.retries == second.retries


def test_metrics_have_expected_keys_and_n() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    run = run_strategy("B", dataset.records, provider())

    for name in (
        "structured_validity",
        "claim_supported_rate",
        "accepted_unsupported",
        "evidence_supported_rate",
        "completion_rate",
    ):
        assert name in run.metrics, name
    assert run.metrics["structured_validity"]["n"] == 3
    assert run.metrics["structured_validity"]["value"] == 1.0
    assert run.metrics["completion_rate"]["n"] == 3
    assert run.metrics["completion_rate"]["ci"] is not None
    assert "retrieval_recall_at_k" not in run.metrics


def test_c_reports_retrieval_recall() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    run = run_strategy("C", dataset.records, provider())
    recall = run.metrics["retrieval_recall_at_k"]
    assert recall["n"] == 1
    assert recall["value"] == 1.0


def test_d_e_are_not_run_without_metrics() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    for strategy_id in ("D", "E"):
        run = run_strategy(strategy_id, dataset.records, provider())
        assert run.status == "not_run"
        assert run.metrics == {}
        assert run.n == 0
        assert run.notes


def test_deterministic_metrics_ignore_timing() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    run = run_strategy("A", dataset.records, provider())
    values = {name: metric["value"] for name, metric in run.metrics.items()}
    assert values["completion_rate"] == 1.0


def test_empty_dataset_is_rejected(tmp_path: Path) -> None:
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(DatasetError):
        load_dataset(str(empty), EVALS_ROOT)


def test_invalid_dataset_is_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "bad.jsonl"
    bad.write_text("not json\n", encoding="utf-8")
    with pytest.raises(DatasetError):
        load_dataset(str(bad), EVALS_ROOT)


def test_missing_required_fields_are_rejected(tmp_path: Path) -> None:
    incomplete = tmp_path / "incomplete.jsonl"
    incomplete.write_text('{"id": "x"}\n', encoding="utf-8")
    with pytest.raises(DatasetError):
        load_dataset(str(incomplete), EVALS_ROOT)


def test_unknown_dataset_id_is_rejected() -> None:
    with pytest.raises(DatasetError):
        load_dataset("no_such_dataset", EVALS_ROOT)


def test_provider_error_marks_the_run_failed() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    provider_with_failure = MockProvider(
        {"Synthetic task: retrieval for hf_dev_0001": {"error": "unavailable"}}
    )
    run = run_strategy("A", dataset.records, provider_with_failure)
    assert run.status == "failed"
    assert run.failedRecordIds == ["hf_dev_0001"]


def test_unsupported_claim_rate_is_reported_with_interval() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    run = run_strategy("B", dataset.records, provider())
    rate = run.metrics["unsupported_claim_rate"]
    assert rate["n"] == 1
    assert rate["value"] is not None
    assert rate["ci"] is not None
    lower, upper = rate["ci"]
    assert 0.0 <= lower <= rate["value"] <= upper <= 1.0


def test_unsupported_claim_rate_is_undefined_without_claims(tmp_path: Path) -> None:
    path = tmp_path / "no_claims.jsonl"
    record = {
        "id": "nc_dev_0001",
        "task": "resume_extraction",
        "split": "dev",
        "input": {"text": "hello resume"},
        "expected": {"fullName": "Fixture Person"},
    }
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    dataset = load_dataset(str(path), EVALS_ROOT)
    run = run_strategy("A", dataset.records, provider())
    rate = run.metrics["unsupported_claim_rate"]
    assert rate["value"] is None
    assert rate["undefinedReason"]


def test_percentile_interpolates_small_samples() -> None:
    values = [1.0, 2.0, 100.0]
    p50 = percentile(values, 0.50)
    p95 = percentile(values, 0.95)
    assert p50 == 2.0
    assert p95 == pytest.approx(90.2)
    assert p50 is not None and p95 is not None
    assert p50 < p95


def test_invalid_output_is_not_accepted() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    bad_provider = MockProvider(
        {"Synthetic task: retrieval for hf_dev_0001": {"text": "not json"}}
    )
    run = run_strategy("A", dataset.records, bad_provider)
    assert run.metrics["invalid_accepted"]["value"] == 0
    assert run.metrics["structured_validity"]["value"] < 1.0


def test_good_fixture_has_zero_invalid_accepted() -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    run = run_strategy("B", dataset.records, provider())
    assert run.metrics["invalid_accepted"]["value"] == 0


def test_socket_guard_during_a_strategy_run(monkeypatch: pytest.MonkeyPatch) -> None:
    dataset = load_dataset(str(DATASET), EVALS_ROOT)
    loop = asyncio.new_event_loop()

    def invoke(provider: MockProvider, request: Any) -> Any:
        return loop.run_until_complete(provider.chat(request))

    def forbid(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr("harness.strategies._invoke", invoke)
    try:
        monkeypatch.setattr(socket, "socket", forbid)
        result = create_strategy("A").run(dataset.records[0], provider())
    finally:
        loop.close()
    assert result.status == "ok"
