"""Statistical helper tests (Wilson interval and seeded bootstrap)."""

from collections.abc import Callable, Sequence
from typing import Any

import pytest
from evaluators.stats import bootstrap_ci, wilson_interval


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def test_wilson_reference_values(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("stats.json")
    for case in fixture["wilson"]:
        lower, upper = wilson_interval(case["successes"], case["n"])
        assert lower == pytest.approx(case["expected"][0], abs=1e-3)
        assert upper == pytest.approx(case["expected"][1], abs=1e-3)


def test_wilson_input_validation(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("stats.json")
    for case in fixture["invalid"]:
        with pytest.raises(ValueError):
            wilson_interval(case["successes"], case["n"])


def test_bootstrap_is_reproducible_with_the_same_seed() -> None:
    values = [0.2, 0.4, 0.6, 0.8]
    first = bootstrap_ci(values, mean, iterations=100, seed=1)
    second = bootstrap_ci(values, mean, iterations=100, seed=1)
    assert first == second


def test_bootstrap_varies_with_a_different_seed() -> None:
    values = [0.2, 0.4, 0.6, 0.8]
    assert bootstrap_ci(values, mean, iterations=100, seed=1) != bootstrap_ci(
        values, mean, iterations=100, seed=2
    )


def test_bootstrap_rejects_empty_values() -> None:
    with pytest.raises(ValueError):
        bootstrap_ci([], mean)
