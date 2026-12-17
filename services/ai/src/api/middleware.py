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
    400: "E_INPUT_INVALID",
    401: "E_UNAUTHORIZED",
    403: "E_FORBIDDEN",
    404: "E_NOT_FOUND",
    405: "E_METHOD_NOT_ALLOWED",
    413: "E_INPUT_TOO_LARGE",
    422: "E_VALIDATION",
    429: "E_RATE_LIMITED",
    500: "E_INTERNAL",
    503: "E_UNAVAILABLE",
}


def route_class(path: str) -> str:
    """Bounded route class only; never log or expose the raw path."""
    if path == "/internal/v1/health":
        return "internal_health"
    if path == "/ready":
        return "ready"
    if path == "/health":
        return "health"
    if path == "/internal/v1/metrics":
        return "metrics"
    if path.startswith("/internal/v1/jobs") or path.startswith("/internal/v1/sessions"):
        return "internal_jobs"
    return "other"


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
        status_code = 500
        error_code: str | None = None
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers[REQUEST_ID_HEADER] = request_id
        except Exception:
            status_code = 500
            error_code = "E_INTERNAL"
            raise
        finally:
            duration_ms = max(0.0, round((time.perf_counter() - started) * 1000, 3))
            bucket = status_bucket(status_code)
            route = route_class(str(request.scope.get("path", "")))
            fields: dict[str, object] = {
                "requestId": request_id,
                "status": bucket,
                "durationMs": duration_ms,
            }
            if status_code >= 400:
                fields["errorCode"] = error_code or _ERROR_CODES.get(
                    status_code, "E_INTERNAL"
                )
            log_event("INFO", "http.request", fields)
            safe_record_metric(
                "http_requests_total",
                {"service": "ai", "route": route, "status": bucket},
            )
            safe_record_metric(
                "http_request_duration_ms",
                {"service": "ai", "route": route},
                duration_ms,
            )
        return response
