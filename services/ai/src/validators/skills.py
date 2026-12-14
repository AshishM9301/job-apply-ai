"""Deterministic skill normalization (T-022, corrected in T-022A).

The alias map is versioned static data
(``services/ai/src/retrieval/skill_aliases.json``). Text and aliases are both
normalized with the same rules, aliases match longest-first at token
boundaries, and no skill is added unless its surface form is present.

Punctuation mapping (applied before tokenization): ``c#`` -> ``csharp``,
``c++`` -> ``cpp``, ``.net`` -> ``dotnet``, ``node.js`` -> ``nodejs``; other
``.`` characters act as token separators. Canonical names are matchable
surface forms even when not repeated in the alias list. Bare 1-2 letter
aliases (``js``, ``ts``, ``py``, ``ml``, ``go``) are rejected as ambiguous.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from schemas.job_description import NormalizedSkill

ALIAS_MAP_PATH = Path(__file__).resolve().parent.parent / "retrieval" / "skill_aliases.json"

_PUNCTUATION_FORMS = (
    ("c++", "cpp"),
    ("c#", "csharp"),
    (".net", "dotnet"),
    ("node.js", "nodejs"),
)


class AliasMapError(ValueError):
    """The alias map is missing, malformed, or ambiguous."""


@dataclass(frozen=True)
class AliasMap:
    """Versioned alias -> canonical mapping."""

    version: str
    aliases: dict[str, str]

    def canonical_for(self, alias: str) -> str | None:
        return self.aliases.get(alias)


def parse_alias_map(payload: dict[str, Any]) -> AliasMap:
    """Validate and build an alias map from JSON data."""
    version = payload.get("version")
    skills = payload.get("skills")
    if not isinstance(version, str) or not version:
        raise AliasMapError("alias map version is missing")
    if not isinstance(skills, dict):
        raise AliasMapError("alias map skills are missing")

    aliases: dict[str, str] = {}
    for canonical, values in skills.items():
        canonical_name = normalize_text(str(canonical))
        if canonical_name != str(canonical).lower():
            raise AliasMapError("canonical names must be lowercase and stable")
        if not isinstance(values, list):
            raise AliasMapError(f"aliases for {canonical_name} must be a list")
        # The canonical name itself is always a matchable surface form.
        aliases.setdefault(canonical_name, canonical_name)
        for alias in values:
            alias_name = normalize_text(str(alias))
            if len(alias_name) <= 2 and alias_name not in ("c#", "c++"):
                raise AliasMapError(f"ambiguous short alias: {str(alias)}")
            existing = aliases.get(alias_name)
            if existing is not None and existing != canonical_name:
                raise AliasMapError(f"alias maps to multiple skills: {alias_name}")
            aliases[alias_name] = canonical_name
    return AliasMap(version=version, aliases=aliases)


@lru_cache(maxsize=8)
def load_alias_map(path: Path | None = None) -> AliasMap:
    """Load (cached) the alias map; deterministic for a given file."""
    target = path if path is not None else ALIAS_MAP_PATH
    payload: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
    return parse_alias_map(payload)


def normalize_text(text: str) -> str:
    """NFKC, lowercase, documented punctuation mapping, whitespace collapse."""
    normalized = unicodedata.normalize("NFKC", text).lower()
    normalized = re.sub(r"\s+", " ", normalized)
    for source, target in _PUNCTUATION_FORMS:
        normalized = normalized.replace(source, target)
    normalized = re.sub(r"[^\w\s+#]", " ", normalized)
    return " ".join(normalized.split())


def alias_pattern(alias: str) -> re.Pattern[str]:
    """Token-boundary pattern: the alias must not be inside another word."""
    return re.compile(r"(?<![a-z0-9+#])" + re.escape(alias) + r"(?![a-z0-9+#])")


def alias_in_text(alias: str, normalized_text: str) -> bool:
    """True when the already-normalized alias appears at a token boundary."""
    return alias_pattern(alias).search(normalized_text) is not None


def match_skills(text: str, alias_map: AliasMap) -> list[NormalizedSkill]:
    """Match aliases longest-first and return canonical skills sorted by name."""
    normalized = " " + normalize_text(text) + " "
    ordered_aliases = sorted(
        alias_map.aliases,
        key=lambda alias: (-len(alias.split()), -len(alias), alias),
    )
    matched: dict[str, str] = {}
    for alias in ordered_aliases:
        if alias_in_text(alias, normalized):
            matched.setdefault(alias_map.aliases[alias], alias)
    return [
        NormalizedSkill(canonical=canonical, matched_alias=alias)
        for canonical, alias in sorted(matched.items())
    ]
