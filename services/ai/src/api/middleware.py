"""Request ID middleware."""

import re
import secrets

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def generate_request_id() -> str:
    """Return a cryptographically random opaque request ID."""
    return "req_" + secrets.token_hex(16)


def resolve_request_id(candidate: str | None) -> str:
    """Accept a well-formed client ID, otherwise generate one."""
    if candidate is not None and _REQUEST_ID_PATTERN.fullmatch(candidate):
        return candidate
    return generate_request_id()


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Attach a request ID to request state and to the response header."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
