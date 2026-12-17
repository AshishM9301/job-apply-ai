"""Sanitized exception handlers."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.middleware import REQUEST_ID_HEADER, generate_request_id
from schemas.errors import ErrorBody, ErrorResponse
from storage.jobs import JobRateLimitedError

_HTTP_ERRORS: dict[int, tuple[str, str]] = {
    400: ("E_INPUT_INVALID", "The request was invalid."),
    401: ("E_UNAUTHORIZED", "Authentication is required."),
    403: ("E_FORBIDDEN", "The request is not allowed."),
    404: ("E_NOT_FOUND", "The requested resource was not found."),
    405: ("E_METHOD_NOT_ALLOWED", "The method is not allowed for this resource."),
    413: ("E_INPUT_TOO_LARGE", "The request is too large."),
    422: ("E_VALIDATION", "The request could not be validated."),
    429: ("E_RATE_LIMITED", "Too many requests. Try again shortly."),
    503: ("E_UNAVAILABLE", "The service is unavailable. Try again shortly."),
}


def _request_id(request: Request) -> str:
    request_id = getattr(request.state, "request_id", None)
    if isinstance(request_id, str) and request_id:
        return request_id
    return generate_request_id()


def make_error_response(
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    fields: list[str] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a sanitized error response with the given request ID.

    Also used by authentication middleware, which runs before a Request object
    exists. No exception detail or header value reaches this function.
    """
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, requestId=request_id, fields=fields)
    )
    response_headers = {REQUEST_ID_HEADER: request_id}
    if headers:
        response_headers.update(headers)
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(exclude_none=True),
        headers=response_headers,
    )


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    fields: list[str] | None = None,
) -> JSONResponse:
    return make_error_response(
        status_code, code, message, _request_id(request), fields
    )


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Map HTTP errors to safe codes; never echo the exception detail."""
    status_code = exc.status_code if isinstance(exc, StarletteHTTPException) else 500
    code, message = _HTTP_ERRORS.get(
        status_code, ("E_HTTP_ERROR", "The request could not be completed.")
    )
    return _error_response(request, status_code, code, message)


async def validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return field paths only; never echo the invalid input values."""
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    fields = sorted(
        {
            ".".join(str(part) for part in error["loc"])
            for error in errors
            if error.get("loc")
        }
    )
    return _error_response(
        request, 422, "E_VALIDATION", "The request could not be validated.", fields
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return a generic 500 without exception text or a traceback."""
    return _error_response(request, 500, "E_INTERNAL", "An internal error occurred.")


async def job_not_found_handler(request: Request, exc: Exception) -> JSONResponse:
    return _error_response(
        request, 404, "E_NOT_FOUND", "The requested resource was not found."
    )


async def job_input_invalid_handler(request: Request, exc: Exception) -> JSONResponse:
    return _error_response(request, 400, "E_INPUT_INVALID", "The request was invalid.")


async def job_rate_limited_handler(request: Request, exc: Exception) -> JSONResponse:
    retry_after = (
        exc.retry_after_seconds if isinstance(exc, JobRateLimitedError) else 1
    )
    return make_error_response(
        429,
        "E_RATE_LIMITED",
        "Too many requests. Try again shortly.",
        _request_id(request),
        headers={"Retry-After": str(max(1, int(retry_after)))},
    )


async def job_unavailable_handler(request: Request, exc: Exception) -> JSONResponse:
    return _error_response(
        request, 503, "E_UNAVAILABLE", "The service is unavailable. Try again shortly."
    )
