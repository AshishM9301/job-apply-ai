"""Claim verification metrics against hand-computed fixtures."""

from collections.abc import Callable
from typing import Any

from evaluators.claims import (
    accepted_unsupported_claims,
    supported_rate,
    unsupported_rate,
    verifier_false_negative_rate,
    verifier_false_positive_rate,
)


def test_primary_claim_fixture(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("claims.json")
    case = fixture["primary"]
    gold = case["gold"]
    predicted = case["predicted"]
    ids = case["exampleIds"]
    expected = case["expected"]

    assert supported_rate(gold, predicted, ids).value == expected["supportedRate"]
    assert unsupported_rate(gold, predicted, ids).value == expected["unsupportedRate"]
    assert verifier_false_positive_rate(gold, predicted, ids).value == expected[
        "falsePositiveRate"
    ]
    assert verifier_false_negative_rate(gold, predicted, ids).value == expected[
        "falseNegativeRate"
    ]
    accepted = accepted_unsupported_claims(gold, predicted, ids)
    assert accepted.value == expected["acceptedUnsupported"]
    assert [detail.exampleId for detail in accepted.details] == ["c3"]


def test_zero_supported_is_undefined_not_zero(
    load_metric_fixture: Callable[[str], dict[str, Any]],
) -> None:
    fixture = load_metric_fixture("claims.json")
    case = fixture["zero_supported"]
    result = supported_rate(case["gold"], case["predicted"], case["exampleIds"])
    assert result.value is None
    assert result.undefinedReason == "no examples in class"
