"""Metric contract rules: explicit undefined values and ID-only details."""

from collections.abc import Callable
from typing import Any

import pytest
from evaluators.classification import f1, precision
from evaluators.extraction import per_field_prf
from evaluators.structured import structured_output_validity
from evaluators.types import MetricResult
from evaluators.workflow import WorkflowOutcome, completion_rate

SENTINEL = "CANARY_METRIC_SENTINEL_text"


def test_undefined_requires_a_reason() -> None:
    with pytest.raises(ValueError, match="undefinedReason"):
        MetricResult(name="precision", value=None, n=0)


def test_defined_metric_rejects_a_reason() -> None:
    with pytest.raises(ValueError, match="undefinedReason"):
        MetricResult(name="precision", value=0.5, n=2, undefinedReason="not really")


def test_empty_input_is_undefined_not_zero() -> None:
    result = precision([], [])
    assert result.value is None
    assert result.undefinedReason
    assert result.n == 0


def test_data_undefined_returns_none_metric_everywhere() -> None:
    structured = structured_output_validity([])
    workflow = completion_rate([])
    for result in (structured, workflow):
        assert result.value is None
        assert result.undefinedReason
        assert result.n == 0


def test_programmer_errors_raise_value_error() -> None:
    with pytest.raises(ValueError, match="retries"):
        completion_rate(
            [
                WorkflowOutcome(
                    exampleId="w1",
                    completed=True,
                    retries=-1,
                    selectedTool=None,
                    expectedTool=None,
                )
            ]
        )
    with pytest.raises(ValueError, match="same length"):
        precision([["a"]], [])


def test_details_never_contain_record_values() -> None:
    references = [{"skills": [SENTINEL]}]
    predictions: list[dict[str, Any]] = [{"skills": []}]
    scores = per_field_prf(references, predictions, ["skills"])
    rendered = repr(scores)
    assert SENTINEL not in rendered


def _fixture_check(case: dict[str, Any]) -> bool:
    result = precision(
        case["references"], case["predictions"], case.get("labels"), case["average"]
    )
    expected = case["expected"]["value"]
    return result.value is not None and abs(result.value - expected) < 1e-9


def test_real_mutated_fixture_is_rejected(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    good_case = next(
        case
        for case in load_metric_fixture("classification.json")["cases"]
        if case["id"] == "perfect_binary"
    )
    mutated_case = load_metric_fixture("mutated_bad_value.json")

    assert _fixture_check(good_case) is True
    assert _fixture_check(mutated_case) is False


def test_f1_bootstrap_is_seeded_and_reproducible() -> None:
    references = [["a"], ["b"], ["a", "b"], ["a"], []]
    predictions = [["a"], ["a"], ["a"], ["b"], ["b"]]
    first = f1(references, predictions, ["a", "b"], seed=1)
    same_seed = f1(references, predictions, ["a", "b"], seed=1)
    other_seed = f1(references, predictions, ["a", "b"], seed=2)

    assert first.ci is not None
    assert first.ci == same_seed.ci
    assert first.ci != other_seed.ci
