"""Pure, version-aware prompt registry and deterministic lock generation."""

import json
import re
from collections.abc import Iterable
from pathlib import Path

from prompts.base import BASE_RESUME_ANALYSIS
from prompts.base_v1 import BASE_RESUME_ANALYSIS_V1
from prompts.canonical import content_hash
from prompts.errors import (
    PromptIntegrityError,
    PromptNotFoundError,
    PromptVersionNotFoundError,
)
from prompts.types import PromptEntry

_ENTRIES: tuple[PromptEntry, ...] = (
    BASE_RESUME_ANALYSIS_V1,
    BASE_RESUME_ANALYSIS,
)
_SEMVER = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
LOCK_PATH = Path(__file__).with_name("registry.lock.json")


def semver_key(version: str) -> tuple[int, int, int]:
    """Numeric semver ordering; malformed versions are an integrity error."""
    if not isinstance(version, str) or _SEMVER.fullmatch(version) is None:
        raise PromptIntegrityError("Invalid prompt version.")
    major, minor, patch = version.split(".")
    return int(major), int(minor), int(patch)


class PromptRegistry:
    """Injectable, read-only index of every version of every prompt.

    Constructing it validates semver and rejects duplicate (id, version)
    pairs; after construction nothing mutates. No I/O or provider import.
    """

    def __init__(self, entries: Iterable[PromptEntry]) -> None:
        self._entries = tuple(entries)
        seen: set[tuple[str, str]] = set()
        by_id: dict[str, list[PromptEntry]] = {}
        for entry in self._entries:
            semver_key(entry.version)
            key = (entry.id, entry.version)
            if key in seen:
                raise PromptIntegrityError("Duplicate prompt identifier and version.")
            seen.add(key)
            by_id.setdefault(entry.id, []).append(entry)
        self._by_id = {
            prompt_id: tuple(
                sorted(versions, key=lambda entry: semver_key(entry.version))
            )
            for prompt_id, versions in by_id.items()
        }

    def get(self, prompt_id: str, version: str | None = None) -> PromptEntry:
        """Return the highest version, or an exact version; value-free errors."""
        versions = self._by_id.get(prompt_id)
        if not versions:
            raise PromptNotFoundError("Unknown prompt identifier.")
        if version is None:
            return versions[-1]
        if _SEMVER.fullmatch(version) is None:
            raise PromptVersionNotFoundError("Invalid prompt version.")
        for entry in versions:
            if entry.version == version:
                return entry
        raise PromptVersionNotFoundError("Unknown prompt version.")

    def list_entries(self) -> tuple[PromptEntry, ...]:
        """Return all entries sorted by ID then numeric version."""
        return tuple(
            sorted(
                self._entries,
                key=lambda entry: (entry.id, semver_key(entry.version)),
            )
        )

    def expected_lock(self) -> list[dict[str, str]]:
        """Pin every entry as {id, version, sha256}, sorted by ID and version."""
        return [
            {
                "id": entry.id,
                "version": entry.version,
                "sha256": content_hash(entry),
            }
            for entry in self.list_entries()
        ]


_REGISTRY = PromptRegistry(_ENTRIES)


def get(prompt_id: str, version: str | None = None) -> PromptEntry:
    return _REGISTRY.get(prompt_id, version)


def list_entries() -> tuple[PromptEntry, ...]:
    return _REGISTRY.list_entries()


def expected_lock() -> list[dict[str, str]]:
    return _REGISTRY.expected_lock()


def read_lock() -> list[dict[str, str]]:
    """Read the pinned lock file (explicit call only, never at import)."""
    records = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise PromptIntegrityError("The prompt lock file is malformed.")
    return records


def verify_lock(records: list[dict[str, str]] | None = None) -> bool:
    """Return True only when the lock exactly matches every registry entry."""
    candidate = records if records is not None else read_lock()
    return candidate == expected_lock()
