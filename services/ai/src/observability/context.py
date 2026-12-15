"""Request-scoped correlation context for handlers (T-012)."""

from fastapi import Request

from api.middleware import resolve_request_id
from observability.redact import is_request_id


def request_context(request: Request) -> dict[str, str]:
    """Return the verified request ID from state; replace malformed values."""
    candidate = getattr(request.state, "request_id", None)
    request_id = candidate if is_request_id(candidate) else resolve_request_id(None)
    return {"requestId": str(request_id)}
