"""Request ID middleware and one structured http.request event."""

import re
import secrets
import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from observability.logger import log_event
from observability.metrics import safe_record_metric

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

_ERROR_CODES = {
    401: "E_UNAUTHORIZED",
    403: "E_FORBIDDEN",
    404: "E_NOT_FOUND",
    413: "E_INPUT_TOO_LARGE",
    429: "E_RATE_LIMITED",
    503: "E_UNAVAILABLE",
}


def generate_request_id() -> str:
    """Return a cryptographically random opaque request ID."""
    return "req_" + secrets.token_hex(16)


def resolve_request_id(candidate: str | None) -> str:
    """Accept a well-formed client ID, otherwise generate one."""
    if candidate is not None and _REQUEST_ID_PATTERN.fullmatch(candidate):
        return candidate
    return generate_request_id()


def status_bucket(status_code: int) -> str:
    """Coarse status class only; never the path or query string."""
    return f"{status_code // 100}xx"


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Attach a request ID and emit one allowlisted HTTP event per request."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        started = time.perf_counter()
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        duration_ms = max(0.0, round((time.perf_counter() - started) * 1000, 3))
        bucket = status_bucket(response.status_code)
        fields: dict[str, object] = {
            "requestId": request_id,
            "status": bucket,
            "durationMs": duration_ms,
        }
        if response.status_code >= 400:
            fields["errorCode"] = _ERROR_CODES.get(response.status_code, "E_INTERNAL")
        log_event("INFO", "http.request", fields)
        safe_record_metric(
            "http_requests_total", {"service": "ai", "route": "other", "status": bucket}
        )
        safe_record_metric(
            "http_request_duration_ms", {"service": "ai", "route": "other"}, duration_ms
        )
        return response
