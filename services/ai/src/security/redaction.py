"""Deterministic PII minimization preprocessor (T-023).

This is a **minimization control, not anonymization**. It removes direct
identifiers (email, phone, URL, street address) before inference while
preserving professional facts. It does not claim anonymity or zero-knowledge
processing.

Explicit non-goals / documented limits:
- No NER: names, employers, universities, and uncommon formats may survive.
- No reversible tokenization: placeholders have no mapping back to values.
- Address detection is heuristic: city/state/ZIP lines are not separately
  targeted, and free-form addresses may be missed.
- No guarantee of anonymity; the hosted service still sees the remaining text.
"""

import re
from collections.abc import Callable
from enum import StrEnum
from typing import Literal

from pydantic import Field, field_validator

from schemas.base import ContractModel

MAX_PLACEHOLDER = 64


class RedactionCategory(StrEnum):
    EMAIL = "email"
    PHONE = "phone"
    URL = "url"
    ADDRESS = "address"


class RedactionPolicy(ContractModel):
    """Versioned category toggles and fixed placeholders."""

    version: Literal["1.0.0"] = "1.0.0"
    redact_email: bool = True
    redact_phone: bool = True
    redact_url: bool = True
    redact_address: bool = True
    placeholders: dict[RedactionCategory, str] = Field(
        default_factory=lambda: {
            RedactionCategory.EMAIL: "[EMAIL]",
            RedactionCategory.PHONE: "[PHONE]",
            RedactionCategory.URL: "[URL]",
            RedactionCategory.ADDRESS: "[ADDRESS]",
        }
    )

    @field_validator("placeholders")
    @classmethod
    def _valid_placeholders(
        cls, values: dict[RedactionCategory, str]
    ) -> dict[RedactionCategory, str]:
        if set(values) != set(RedactionCategory):
            raise ValueError("placeholders must define every category")
        for placeholder in values.values():
            if not placeholder.strip() or len(placeholder) > MAX_PLACEHOLDER:
                raise ValueError("placeholder is empty or too long")
            if re.search(r"[\w@]", placeholder):
                raise ValueError("placeholder must not match a redaction pattern")
        if len(set(values.values())) != len(values):
            raise ValueError("placeholders must be distinct")
        return values


class RedactionResult(ContractModel):
    """Redacted text, per-category counts, and policy version - no values or mapping."""

    text: str
    counts: dict[RedactionCategory, int]
    policy_version: str


# Priority order: URL before email/address/phone, because a URL may contain
# '@' and digit runs. Each pattern matches a whole candidate token.
URL_PATTERN = re.compile(
    r"(?<![\w@])(?:https?://|www\.)[^\s<>\"']+",
    re.IGNORECASE,
)
EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])[\w.%+-]+@[\w-]+(?:\.[\w-])*\.[A-Za-z]{2,}(?![\w-])",
    re.UNICODE,
)
ADDRESS_PATTERN = re.compile(
    r"\b\d{1,6}\s+(?:[A-Z][\w.'-]*\s+){0,3}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl)\b",
    re.IGNORECASE,
)
PHONE_CANDIDATE = re.compile(
    r"(?<![\w])(?:\+?\d{1,3}[-.\s]?)?(?:\(\d{2,4}\)[-.\s]?|\d{2,4}[-.\s]?)"
    r"\d{2,4}[-.\s]?\d{2,4}(?![\w])"
)


def _is_phone_candidate(value: str) -> bool:
    """Conservative digit-count check: at least 10 digits, at most 15."""
    digits = re.sub(r"\D", "", value)
    return 10 <= len(digits) <= 15


DEFAULT_POLICY = RedactionPolicy()


def redact(
    text: str, policy: RedactionPolicy = DEFAULT_POLICY
) -> RedactionResult:
    """Return minimized text and per-category counts (never matched values)."""
    counts = {category: 0 for category in RedactionCategory}
    current = text

    def replace(
        pattern: re.Pattern[str],
        category: RedactionCategory,
        predicate: Callable[[str], bool] | None = None,
    ) -> None:
        nonlocal current
        if not getattr(policy, f"redact_{category.value}"):
            return
        placeholder = policy.placeholders[category]

        def substitute(match: re.Match[str]) -> str:
            if predicate is not None and not predicate(match.group(0)):
                return match.group(0)
            counts[category] += 1
            return placeholder

        current = pattern.sub(substitute, current)

    replace(URL_PATTERN, RedactionCategory.URL)
    replace(EMAIL_PATTERN, RedactionCategory.EMAIL)
    replace(ADDRESS_PATTERN, RedactionCategory.ADDRESS)
    replace(PHONE_CANDIDATE, RedactionCategory.PHONE, _is_phone_candidate)

    return RedactionResult(
        text=current,
        counts=counts,
        policy_version=policy.version,
    )
