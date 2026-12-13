"""Synthetic-data PII and canary safety scan (T-013).

Rules (see ``services/ai/evals/README.md``):
- emails must be ``*@example.invalid``;
- URL hosts must be ``example.invalid`` or a subdomain of it;
- phone numbers must use the ``555-01xx`` exchange/line range;
- SSN-like values are rejected (no test SSNs are used);
- high-entropy token runs are rejected unless they are declared canaries or
  synthetic IDs.

The scan reports record IDs and categories only. It never reports the matched
value.
"""

import re
from collections.abc import Iterable
from typing import Any

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
URL_RE = re.compile(r"https?://([^/\s\"'<>]+)")
PHONE_RE = re.compile(
    r"(?<![\d-])(?:\+?1[-. ]?)?(?:\(?\d{3}\)?[-. ]?)\d{3}[-. ]?\d{4}(?![\d-])"
)
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
HEX_RE = re.compile(r"\b[0-9a-fA-F]{32,}\b")
TOKEN_RE = re.compile(r"[A-Za-z0-9+/_=-]{32,}")

ALLOWED_EMAIL_DOMAIN = "example.invalid"
ALLOWED_URL_HOST_SUFFIX = "example.invalid"
CANARY_PREFIX = "CANARY_"
SYNTHETIC_ID_RE = re.compile(r"^[a-z]{2,4}_[a-z0-9_]+$")


def _phone_is_allowed(raw: str) -> bool:
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("1") and len(digits) == 11:
        digits = digits[1:]
    if len(digits) != 10:
        return False
    exchange = digits[3:6]
    line = digits[6:]
    return exchange == "555" and line.startswith("01")


def _iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)


def scan_string(value: str) -> list[str]:
    """Return the PII categories found in one string (never the values)."""
    categories: list[str] = []

    for match in EMAIL_RE.findall(value):
        if not match.lower().endswith("@" + ALLOWED_EMAIL_DOMAIN):
            categories.append("email")

    for host in URL_RE.findall(value):
        plain_host = host.split("@")[-1].split(":")[0].lower()
        if not (
            plain_host == ALLOWED_URL_HOST_SUFFIX
            or plain_host.endswith("." + ALLOWED_URL_HOST_SUFFIX)
        ):
            categories.append("url")

    for match in PHONE_RE.findall(value):
        if not _phone_is_allowed(match):
            categories.append("phone")

    if SSN_RE.search(value):
        categories.append("ssn")

    if HEX_RE.search(value):
        categories.append("high-entropy")

    for token in TOKEN_RE.findall(value):
        if token.startswith(CANARY_PREFIX) or SYNTHETIC_ID_RE.match(token):
            continue
        categories.append("high-entropy")
        break

    return sorted(set(categories))


def scan_record(record: dict[str, Any]) -> list[str]:
    """Return the sorted PII categories found anywhere in one record."""
    categories: set[str] = set()
    for value in _iter_strings(record):
        categories.update(scan_string(value))
    return sorted(categories)
