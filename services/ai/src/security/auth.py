"""HMAC request authentication for every `/internal/v1/*` route (T-009)."""

import hmac
import logging
import re
import time
from collections.abc import Callable
from typing import Any, cast

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from api.errors import make_error_response
from api.middleware import resolve_request_id
from security.canonical import compute_signature
from security.nonce import NonceStore, NonceStoreUnavailable

logger = logging.getLogger("applysmart.ai.auth")

MAX_BODY_BYTES = 1024 * 1024
MAX_SKEW_SECONDS = 30
EXEMPT_PATHS = frozenset({"/internal/v1/health", "/ready"})
PROTECTED_ROOT = "/internal/v1"
PROTECTED_PREFIX = "/internal/v1/"

_TIMESTAMP_RE = re.compile(r"^[1-9][0-9]*$")
_NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")
_SIGNATURE_RE = re.compile(r"^[0-9a-f]{64}$")


def _decode(value: bytes | None) -> str:
    if value is None:
        return ""
    try:
        return value.decode("ascii")
    except UnicodeDecodeError:
        return ""


class InternalAuthMiddleware:
    """Verify timestamp, nonce shape, signature, then claim the nonce.

    Verification order is deliberate: a bad signature must never consume a
    legitimate nonce. The nonce is claimed only after every other check passes.
    """

    def __init__(
        self,
        app: ASGIApp,
        secret: str | None,
        nonce_store: NonceStore,
        now: Callable[[], float] | None = None,
        max_body_bytes: int = MAX_BODY_BYTES,
    ) -> None:
        self.app = app
        self._secret = secret
        self._nonce_store = nonce_store
        self._now = now or time.time
        self._max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        if path in EXEMPT_PATHS or not (
            path == PROTECTED_ROOT or path.startswith(PROTECTED_PREFIX)
        ):
            await self.app(scope, receive, send)
            return

        state = cast(dict[str, Any], scope.setdefault("state", {}))
        headers = {
            name.lower(): value for name, value in scope.get("headers", [])
        }
        request_id = str(
            state.get("request_id")
            or resolve_request_id(_decode(headers.get(b"x-request-id")))
        )
        state["request_id"] = request_id

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > self._max_body_bytes:
                await make_error_response(
                    413,
                    "E_INPUT_TOO_LARGE",
                    "The request is too large.",
                    request_id,
                )(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        if self._secret is None:
            reason: str | None = "not_configured"
        else:
            reason = await self._verify(
                headers,
                str(scope.get("method", "GET")).upper(),
                path,
                bytes(body),
                bytes(scope.get("query_string", b"")),
            )

        if reason is not None:
            # Only a stable reason code and the opaque request ID are logged.
            logger.warning("internal auth rejected reason=%s request_id=%s", reason, request_id)
            if reason == "store_unavailable":
                response = make_error_response(
                    503,
                    "E_UNAVAILABLE",
                    "The service is unavailable. Try again shortly.",
                    request_id,
                )
            else:
                response = make_error_response(
                    401,
                    "E_UNAUTHORIZED",
                    "Authentication is required.",
                    request_id,
                )
            await response(scope, receive, send)
            return

        async def replay_receive() -> Message:
            return cast(
                Message,
                {"type": "http.request", "body": bytes(body), "more_body": False},
            )

        await self.app(scope, replay_receive, send)

    async def _verify(
        self,
        headers: dict[bytes, bytes],
        method: str,
        path: str,
        body: bytes,
        query_string: bytes,
    ) -> str | None:
        timestamp = _decode(headers.get(b"x-applysmart-timestamp"))
        nonce = _decode(headers.get(b"x-applysmart-nonce"))
        signature = _decode(headers.get(b"x-applysmart-signature"))
        if not (timestamp and nonce and signature):
            return "missing_credentials"
        if query_string:
            return "query_not_covered"
        if not _TIMESTAMP_RE.fullmatch(timestamp):
            return "bad_timestamp"
        if abs(self._now() - int(timestamp)) > MAX_SKEW_SECONDS:
            return "bad_timestamp"
        if not _NONCE_RE.fullmatch(nonce):
            return "bad_nonce"
        if not _SIGNATURE_RE.fullmatch(signature):
            return "bad_signature"
        assert self._secret is not None
        expected = compute_signature(self._secret, timestamp, nonce, method, path, body)
        if not hmac.compare_digest(signature, expected):
            return "bad_signature"
        try:
            claimed = await self._nonce_store.claim(nonce)
        except NonceStoreUnavailable:
            return "store_unavailable"
        return None if claimed else "replay"
