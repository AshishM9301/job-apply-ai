"""Shared helpers for evaluator tests (T-013A)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from evaluators.types import MetricResult

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "metrics"


@pytest.fixture
def load_metric_fixture() -> Callable[[str], dict[str, Any]]:
    """Return a loader for a hand-computed metric fixture."""

    def load(name: str) -> dict[str, Any]:
        data: dict[str, Any] = json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))
        return data

    return load


@pytest.fixture
def assert_ci_bounds() -> Callable[[MetricResult], None]:
    """Assert 0 <= lower <= value <= upper <= 1 whenever an interval is present."""

    def check(result: MetricResult) -> None:
        if result.ci is None or result.value is None:
            return
        lower, upper = result.ci
        assert 0.0 <= lower <= result.value <= upper <= 1.0

    return check
