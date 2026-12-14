"""Deterministic validation of model text against a Pydantic contract (T-016).

Model output is untrusted data: it is parsed, size-bounded, and validated.
Failure details are dotted field paths and Pydantic error types only - never
the invalid values.
"""

import json

from pydantic import BaseModel, ValidationError

from schemas.validation import ValidationOutcome

# Hard cap on the text accepted for validation (1 MiB of UTF-8).
MAX_INPUT_BYTES = 1024 * 1024


def _dotted(location: tuple[int | str, ...]) -> str:
    return ".".join(str(part) for part in location)


def validate_output(text: str, model_type: type[BaseModel]) -> ValidationOutcome:
    """Parse and validate ``text`` against ``model_type``.

    Codes: ``too_large`` (size bound), ``invalid_json`` (parse failure),
    ``schema`` (Pydantic validation failure).
    """
    if len(text.encode("utf-8")) > MAX_INPUT_BYTES:
        return ValidationOutcome(valid=False, code="too_large", paths=[])

    try:
        json.loads(text)
    except (ValueError, TypeError):
        return ValidationOutcome(valid=False, code="invalid_json", paths=[])

    try:
        value = model_type.model_validate_json(text)
    except ValidationError as error:
        paths: list[str] = []
        error_types: list[str] = []
        for issue in error.errors(include_url=False, include_input=False, include_context=False):
            paths.append(_dotted(issue.get("loc", ())))
            error_types.append(str(issue.get("type", "unknown")))
        return ValidationOutcome(
            valid=False,
            code="schema",
            paths=paths,
            error_types=error_types,
        )

    return ValidationOutcome(valid=True, value=value, code=None, paths=[])
