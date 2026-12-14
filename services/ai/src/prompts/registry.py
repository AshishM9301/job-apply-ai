"""In-code prompt registry with versioned lookup and pinned content hashes."""

import json
import re
from pathlib import Path

from prompts.base import BASE_RESUME_ANALYSIS
from prompts.canonical import content_hash
from prompts.errors import (
    PromptIntegrityError,
    PromptNotFoundError,
    PromptVersionNotFoundError,
)
from prompts.types import PromptEntry

_ENTRIES: tuple[PromptEntry, ...] = (BASE_RESUME_ANALYSIS,)
_BY_ID: dict[str, PromptEntry] = {entry.id: entry for entry in _ENTRIES}
_SEMVER = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
LOCK_PATH = Path(__file__).with_name("registry.lock.json")


def get(prompt_id: str, version: str | None = None) -> PromptEntry:
    """Return the latest entry, or the requested version; value-free errors."""
    entry = _BY_ID.get(prompt_id)
    if entry is None:
        raise PromptNotFoundError("Unknown prompt identifier.")
    if version is None:
        return entry
    if version == entry.version and _SEMVER.fullmatch(version):
        return entry
    raise PromptVersionNotFoundError("Unknown prompt version.")


def list_entries() -> tuple[PromptEntry, ...]:
    """Return all entries sorted by stable ID."""
    return tuple(sorted(_ENTRIES, key=lambda entry: entry.id))


def expected_lock() -> list[dict[str, str]]:
    """Compute the lock file content from the registry, sorted by ID."""
    return [
        {
            "id": entry.id,
            "version": entry.version,
            "sha256": content_hash(entry),
        }
        for entry in list_entries()
    ]


def read_lock() -> list[dict[str, str]]:
    """Read the pinned lock file (explicit call only, never at import)."""
    records = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise PromptIntegrityError("The prompt lock file is malformed.")
    return records


def verify_lock(records: list[dict[str, str]] | None = None) -> bool:
    """Return True only when the lock exactly matches the registry."""
    candidate = records if records is not None else read_lock()
    return candidate == expected_lock()
