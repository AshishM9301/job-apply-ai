"""Strategy behaviour (T-015)."""

import json
from pathlib import Path
from typing import Any

import pytest
from harness.errors import ArgumentError
from harness.strategies import DatasetRecord, create_strategy, select_evidence

from models.mock import MockProvider

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "harness"


def provider() -> MockProvider:
    fixtures: dict[str, dict[str, Any]] = json.loads(
        (FIXTURES / "mock_fixtures.json").read_text(encoding="utf-8")
    )
    return MockProvider(fixtures)


def record(
    record_id: str = "hf_dev_0001",
    task: str = "retrieval",
    input_payload: dict[str, Any] | None = None,
    expected: dict[str, Any] | None = None,
) -> DatasetRecord:
    return DatasetRecord(
        recordId=record_id,
        task=task,
        split="dev",
        input=input_payload
        or {
            "query": "caching",
            "evidence": [
                {"id": "ev_hf_dev_0001_a", "text": "Added a cache layer"},
                {"id": "ev_hf_dev_0001_b", "text": "Ran interviews"},
            ],
        },
        expected=expected or {"relevantEvidenceIds": ["ev_hf_dev_0001_a"]},
    )


def test_a_b_c_produce_ok_results() -> None:
    for strategy_id in ("A", "B", "C"):
        result = create_strategy(strategy_id).run(record(), provider())
        assert result.status == "ok"
        assert result.calls == 1
        assert result.output is not None
        assert result.usage is not None
        assert result.latencyMs >= 0


def test_c_selects_lexical_top_k() -> None:
    result = create_strategy("C").run(record(), provider())
    assert result.selectedEvidenceIds == ["ev_hf_dev_0001_a", "ev_hf_dev_0001_b"]


def test_select_evidence_is_stable() -> None:
    selected, ranked = select_evidence(record())
    assert ranked == ["ev_hf_dev_0001_a", "ev_hf_dev_0001_b"]
    assert selected == [
        ("ev_hf_dev_0001_a", "Added a cache layer"),
        ("ev_hf_dev_0001_b", "Ran interviews"),
    ]


def test_d_e_are_not_run_placeholders() -> None:
    cases = (
        ("D", "T-026 runtime wrapper not implemented"),
        ("E", "T-026/T-035 not implemented"),
    )
    for strategy_id, reason in cases:
        result = create_strategy(strategy_id).run(record(), provider())
        assert result.status == "not_run"
        assert result.notes == [reason]
        assert result.output is None
        assert result.calls == 0


def test_unknown_strategy_is_rejected() -> None:
    with pytest.raises(ArgumentError):
        create_strategy("Z")
