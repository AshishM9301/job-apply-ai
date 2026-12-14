"""Canonical HMAC string shared with the web signer (T-009).

Both languages implement exactly:

    signature = lowercase_hex(HMAC-SHA256(secret,
        timestamp + "\\n" + nonce + "\\n" + method + "\\n" + path
        + "\\n" + lowercase_hex(SHA-256(raw_body))))

The raw body is hashed, never logged or re-serialized.
"""

import hashlib
import hmac


def hash_body(body: bytes) -> str:
    """Return lowercase hex SHA-256 of the exact bytes (empty body included)."""
    return hashlib.sha256(body).hexdigest()


def path_only(path: str) -> str:
    """Strip query string and fragment; only the request path is signed."""
    cut = len(path)
    for marker in ("?", "#"):
        index = path.find(marker)
        if index >= 0:
            cut = min(cut, index)
    return path[:cut]


def build_canonical_string(
    timestamp: str, nonce: str, method: str, path: str, body: bytes
) -> str:
    """Build the five-line string; method is the uppercase HTTP method."""
    return "\n".join((timestamp, nonce, method, path_only(path), hash_body(body)))


def compute_signature(
    secret: str, timestamp: str, nonce: str, method: str, path: str, body: bytes
) -> str:
    """Return the lowercase hex HMAC-SHA256 signature."""
    canonical = build_canonical_string(timestamp, nonce, method, path, body)
    return hmac.new(secret.encode(), canonical.encode(), hashlib.sha256).hexdigest()
