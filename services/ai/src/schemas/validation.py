"""Validation and repair metadata for structured model output (T-016)."""

from pydantic import BaseModel, ConfigDict, Field


class ValidationOutcome(BaseModel):
    """Result of validating model text against a canonical Pydantic contract.

    ``paths`` holds dotted field paths and ``error_types`` the Pydantic error
    types (``missing``, ``extra_forbidden``, ``string_type``, ``enum``, ...).
    No invalid value, input, or raw error string is ever stored.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    valid: bool
    value: BaseModel | None = None
    code: str | None = None
    paths: list[str] = Field(default_factory=list)
    error_types: list[str] = Field(default_factory=list)
