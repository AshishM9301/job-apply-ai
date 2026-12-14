"""Canonical hashing, inert JSON, and deterministic token estimation."""

import hashlib
import json
import math
from typing import Any

from prompts.errors import PromptAssemblyError

# A conservative estimator: roughly three characters per token plus a fixed
# per-message overhead. It is an estimate, never a provider token count.
PER_MESSAGE_OVERHEAD_TOKENS = 4
CHARS_PER_TOKEN = 3

_FORBIDDEN_SCHEMA_FRAGMENTS = ("</", "<<<", ">>>", "DATA-", "SCHEMA-")


def canonical_entry_bytes(entry: Any) -> bytes:
    """UTF-8 of `id\0version\0system\0developer\0user_template`.

    The NUL separator and field order are part of the contract; changing either
    changes every hash and requires a lock update.
    """
    parts = (entry.id, entry.version, entry.system, entry.developer, entry.user_template)
    return "\x00".join(parts).encode("utf-8")


def content_hash(entry: Any) -> str:
    """Lowercase hex SHA-256 of the canonical entry rendering."""
    return hashlib.sha256(canonical_entry_bytes(entry)).hexdigest()


def canonical_schema_json(schema: dict[str, Any]) -> str:
    """Deterministic, inert JSON for the schema block.

    Rejects mappings whose canonical form contains framing-like sequences so a
    schema can never be used to close a block.
    """
    try:
        rendered = json.dumps(
            schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
    except (TypeError, ValueError):
        raise PromptAssemblyError("The response schema cannot be rendered.") from None
    if any(fragment in rendered for fragment in _FORBIDDEN_SCHEMA_FRAGMENTS):
        raise PromptAssemblyError("The response schema contains framing-like content.")
    return rendered


def estimate_tokens(text: str) -> int:
    """Conservative per-message estimate: ceil(chars / 3) plus overhead."""
    return math.ceil(len(text) / CHARS_PER_TOKEN) + PER_MESSAGE_OVERHEAD_TOKENS
