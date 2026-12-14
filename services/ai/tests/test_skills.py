"""Deterministic skill normalization (T-022 / T-022A)."""

import json

import pytest

from validators.skills import (
    ALIAS_MAP_PATH,
    AliasMapError,
    alias_in_text,
    load_alias_map,
    match_skills,
    normalize_text,
    parse_alias_map,
)


def canonicals(text: str) -> list[str]:
    return [item.canonical for item in match_skills(text, load_alias_map())]


def test_alias_map_version_and_caching() -> None:
    aliases = load_alias_map()
    assert aliases.version == "1.0.0"
    assert load_alias_map() is aliases
    payload = json.loads(ALIAS_MAP_PATH.read_text(encoding="utf-8"))
    assert len(payload["skills"]) >= 20


def test_reviewer_probes() -> None:
    assert canonicals("Python and Java") == ["java", "python"]
    assert canonicals("We use C# and C++") == ["cpp", "csharp"]
    assert canonicals("Node.js and React.js") == ["nodejs", "react"]


def test_canonical_names_are_matchable() -> None:
    assert "python" in canonicals("Python experience")
    assert "typescript" in canonicals("TypeScript required")


def test_multi_word_longest_match() -> None:
    aliases = load_alias_map()
    matched = match_skills("We use machine learning and ML tools", aliases)
    assert [item.canonical for item in matched] == ["machine learning"]


def test_token_boundaries_and_short_alias_removal() -> None:
    assert canonicals("Node.js developer") == ["nodejs"]
    assert "javascript" not in canonicals("Node.js developer")
    assert "javascript" not in canonicals("Some js snippet")
    for banned in ("js", "ts", "py", "ml", "go"):
        with pytest.raises(AliasMapError, match="ambiguous short alias"):
            parse_alias_map({"version": "1.0.0", "skills": {"skill": [banned]}})


def test_case_punctuation_and_preservation() -> None:
    assert normalize_text("  PYTHON3,  PostgreSQL!  ") == "python3 postgresql"
    assert canonicals("We use C# daily") == ["csharp"]
    assert canonicals("Unknown term here") == []


def test_alias_conflict_is_rejected() -> None:
    with pytest.raises(AliasMapError, match="multiple skills"):
        parse_alias_map(
            {"version": "1.0.0", "skills": {"python": ["shared"], "java": ["shared"]}}
        )


def test_alias_in_text_requires_whole_tokens() -> None:
    assert alias_in_text("python", " python required ")
    assert not alias_in_text("python", " pythonic ")
