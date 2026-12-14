"""Claim verification metrics against hand-computed fixtures."""

from collections.abc import Callable
from typing import Any

import pytest
from evaluators.claims import (
    accepted_unsupported_claims,
    supported_rate,
    unsupported_rate,
    verifier_false_negative_rate,
    verifier_false_positive_rate,
)


def test_primary_claim_fixture(
    load_metric_fixture: Callable[[str], dict[str, Any]],
    assert_ci_bounds: Callable[[Any], None],
) -> None:
    fixture = load_metric_fixture("claims.json")
    case = fixture["primary"]
    gold = case["gold"]
    predicted = case["predicted"]
    ids = case["exampleIds"]
    expected = case["expected"]

    results = [
        supported_rate(gold, predicted, ids),
        unsupported_rate(gold, predicted, ids),
        verifier_false_positive_rate(gold, predicted, ids),
        verifier_false_negative_rate(gold, predicted, ids),
    ]
    assert results[0].value == expected["supportedRate"]
    assert results[1].value == expected["unsupportedRate"]
    assert results[2].value == expected["falsePositiveRate"]
    assert results[3].value == expected["falseNegativeRate"]
    for result in results:
        assert_ci_bounds(result)

    accepted = accepted_unsupported_claims(gold, predicted, ids)
    assert accepted.value == expected["acceptedUnsupported"]
    assert accepted.ci is None  # counts carry no interval
    assert [detail.exampleId for detail in accepted.details] == ["c3"]


def test_asymmetric_case_detects_swapped_names(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("claims.json")
    case = fixture["asymmetric"]
    false_positive = verifier_false_positive_rate(
        case["gold"], case["predicted"], case["exampleIds"]
    )
    false_negative = verifier_false_negative_rate(
        case["gold"], case["predicted"], case["exampleIds"]
    )

    assert false_positive.value == pytest.approx(
        case["expected"]["falsePositiveRate"], abs=1e-9
    )
    assert false_negative.value == pytest.approx(case["expected"]["falseNegativeRate"])
    # Swapping the two formulas would fail both assertions above.
    assert false_positive.value != false_negative.value


def test_zero_supported_is_undefined_not_zero(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("claims.json")
    case = fixture["zero_supported"]
    result = supported_rate(case["gold"], case["predicted"], case["exampleIds"])
    assert result.value is None
    assert result.undefinedReason == "no examples in class"
    assert verifier_false_positive_rate(
        case["gold"], case["predicted"], case["exampleIds"]
    ).value is None
