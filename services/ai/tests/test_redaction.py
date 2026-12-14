"""Deterministic PII minimization (T-023)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from schemas.base import ContractModel
from security.redaction import (
    RedactionCategory,
    RedactionPolicy,
    RedactionResult,
    redact,
)

FIXTURE = Path(__file__).parent / "fixtures" / "redaction" / "resume.json"


def test_fixture_redacts_all_direct_identifiers() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = redact(payload["text"])

    for category, expected in payload["expect"].items():
        assert result.counts[RedactionCategory(category)] == expected
    assert result.policy_version == "1.0.0"
    assert result.text.count("[EMAIL]") == 1
    assert result.text.count("[PHONE]") == 1
    assert result.text.count("[URL]") == 1
    assert result.text.count("[ADDRESS]") == 1


def test_professional_facts_are_preserved() -> None:
    text = (
        "Engineer at Example Corp. Jan 2020. Python and C++. 40%, $2M, 3x, 2.1.4. "
        "2020 and 1,000 users. Java 17, Example University."
    )
    result = redact(text)
    assert result.text == text
    assert all(count == 0 for count in result.counts.values())


def test_url_with_userinfo_and_email_fragment_is_redacted_once() -> None:
    text = "See https://user:secret@example.invalid/path?e=jordan@example.invalid for details."
    result = redact(text)
    assert result.counts[RedactionCategory.URL] == 1
    assert result.counts[RedactionCategory.EMAIL] == 0
    assert "example.invalid/path" not in result.text


def test_www_url_is_redacted() -> None:
    result = redact("Portfolio: www.example.invalid/profile")
    assert result.counts[RedactionCategory.URL] == 1
    assert "[URL]" in result.text


def test_multiple_occurrences_count_per_category() -> None:
    result = redact("a@example.invalid b@example.invalid c@example.invalid")
    assert result.counts[RedactionCategory.EMAIL] == 3
    assert result.text.count("[EMAIL]") == 3


def test_idempotent_and_deterministic() -> None:
    text = "Mail jordan@example.invalid or call (415) 555-0102."
    first = redact(text)
    second = redact(first.text)
    assert second.text == first.text
    assert all(count == 0 for count in second.counts.values())
    assert redact(text) == first


def test_empty_multiline_and_unicode() -> None:
    assert redact("").text == ""
    assert redact("").counts == {category: 0 for category in RedactionCategory}
    text = "Línea uno\nCorreo: josé@example.invalid\nDone."
    result = redact(text)
    assert "Línea uno" in result.text
    assert result.counts[RedactionCategory.EMAIL] == 1


def test_policy_toggles_disable_one_category_only() -> None:
    policy = RedactionPolicy(redact_email=False)
    result = redact("jordan@example.invalid or (415) 555-0103", policy)
    assert "jordan@example.invalid" in result.text
    assert result.counts[RedactionCategory.EMAIL] == 0
    assert result.counts[RedactionCategory.PHONE] == 1


def test_policy_validation() -> None:
    with pytest.raises(ValidationError):
        RedactionPolicy(placeholders={RedactionCategory.EMAIL: "[EMAIL]"})
    with pytest.raises(ValidationError):
        RedactionPolicy(
            placeholders={
                RedactionCategory.EMAIL: "a@example.invalid",
                RedactionCategory.PHONE: "[PHONE]",
                RedactionCategory.URL: "[URL]",
                RedactionCategory.ADDRESS: "[ADDRESS]",
            }
        )


def test_sentinel_values_never_appear_in_result_or_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sentinels = [
        "SENTINEL_PERSON@example.invalid",
        "+1 415 555 0199",
        "https://example.invalid/SENTINEL_PATH",
        "987 SENTINEL STREET",
    ]
    result = redact(" ".join(sentinels))
    rendered = result.model_dump_json()
    for value in sentinels:
        assert value not in rendered
        assert value not in caplog.text
    assert isinstance(result, RedactionResult)
    assert isinstance(result, ContractModel)
    assert not hasattr(result, "mapping")
    assert not hasattr(result, "reveal")


def test_address_variants() -> None:
    for address in ("42 Example Rd", "7 Main Boulevard, Apt 3", "100 Fictional Lane"):
        result = redact(address)
        assert result.counts[RedactionCategory.ADDRESS] == 1, address
