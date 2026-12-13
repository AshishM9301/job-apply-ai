"""Error response models."""

from pydantic import BaseModel, ConfigDict


class ErrorBody(BaseModel):
    """Sanitized error payload; never contains stack traces or internals."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    requestId: str
    fields: list[str] | None = None


class ErrorResponse(BaseModel):
    """Top-level error envelope."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorBody
