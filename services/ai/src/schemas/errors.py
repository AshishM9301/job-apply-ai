"""Error response models."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from schemas.base import ContractModel


class ErrorCode(StrEnum):
    """MVP error taxonomy (``ARCHITECTURE.md`` §6.5) plus codes in use today."""

    E_INPUT_INVALID = "E_INPUT_INVALID"
    E_INPUT_TOO_LARGE = "E_INPUT_TOO_LARGE"
    E_UNSUPPORTED_DOCUMENT = "E_UNSUPPORTED_DOCUMENT"
    E_SESSION_EXPIRED = "E_SESSION_EXPIRED"
    E_NOT_FOUND = "E_NOT_FOUND"
    E_RATE_LIMITED = "E_RATE_LIMITED"
    E_INFERENCE_UNAVAILABLE = "E_INFERENCE_UNAVAILABLE"
    E_SCHEMA_INVALID = "E_SCHEMA_INVALID"
    E_UNSUPPORTED_CLAIM = "E_UNSUPPORTED_CLAIM"
    E_CANCELLED = "E_CANCELLED"
    E_TIMEOUT = "E_TIMEOUT"
    E_INTERNAL = "E_INTERNAL"
    E_VALIDATION = "E_VALIDATION"
    E_UNAUTHORIZED = "E_UNAUTHORIZED"
    E_FORBIDDEN = "E_FORBIDDEN"
    E_METHOD_NOT_ALLOWED = "E_METHOD_NOT_ALLOWED"
    E_UNAVAILABLE = "E_UNAVAILABLE"
    E_HTTP_ERROR = "E_HTTP_ERROR"


def _validate_error_code(value: str) -> str:
    """Reject codes outside the taxonomy without echoing the supplied value."""
    try:
        ErrorCode(value)
    except ValueError:
        allowed = ", ".join(code.value for code in ErrorCode)
        raise ValueError(f"must be one of: {allowed}") from None
    return value


# The API error handler (out of scope here) passes a plain ``str``, so the
# field is str-compatible for type checking while validating against ErrorCode
# at runtime and exporting the enum in JSON Schema.
ErrorCodeField = Annotated[
    str,
    AfterValidator(_validate_error_code),
    Field(json_schema_extra={"enum": [code.value for code in ErrorCode]}),
]


class ErrorBody(ContractModel):
    """Sanitized error payload; never contains stack traces or internals."""

    code: ErrorCodeField
    message: str
    # Stays camelCase: the existing API error handler (out of scope) constructs
    # it with this keyword, and mypy checks constructor parameter names.
    requestId: str | None = None
    fields: list[str] | None = None


class ErrorResponse(ContractModel):
    """Top-level error envelope."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    error: ErrorBody
