"""Shared helpers for evaluator tests (T-013A)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "metrics"


@pytest.fixture
def load_metric_fixture() -> Callable[[str], dict[str, Any]]:
    """Return a loader for a hand-computed metric fixture."""

    def load(name: str) -> dict[str, Any]:
        data: dict[str, Any] = json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))
        return data

    return load
