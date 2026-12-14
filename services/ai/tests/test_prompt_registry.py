"""Versioned prompt registry and lock-file tests (T-018)."""

import re
from dataclasses import replace

import pytest

from prompts.canonical import content_hash
from prompts.errors import (
    PromptNotFoundError,
    PromptVersionNotFoundError,
)
from prompts.registry import expected_lock, get, list_entries, read_lock, verify_lock

SEMVER = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
FORBIDDEN_TEMPLATE_PATTERNS = (
    "APPLYSMART_",
    "redis://",
    "Bearer ",
    "cookie",
    "session",
    "http://",
    "https://",
    "localhost",
)


def test_entries_have_stable_ids_versions_and_content() -> None:
    entries = list_entries()
    assert entries
    assert [entry.id for entry in entries] == sorted(entry.id for entry in entries)
    for entry in entries:
        assert re.fullmatch(r"[a-z][a-z0-9_.]*", entry.id)
        assert SEMVER.fullmatch(entry.version)
        assert entry.system.strip()
        assert entry.developer.strip()
        assert entry.user_template.strip()
        assert entry.inputs


def test_lookup_by_id_and_version() -> None:
    entry = list_entries()[0]
    assert get(entry.id) == entry
    assert get(entry.id, entry.version) == entry
    with pytest.raises(PromptNotFoundError) as missing:
        get("does.not.exist")
    assert "does.not.exist" not in str(missing.value)
    with pytest.raises(PromptVersionNotFoundError) as wrong_version:
        get(entry.id, "9.9.9")
    assert "9.9.9" not in str(wrong_version.value)


def test_content_hash_is_stable_hex_and_changes_with_any_field() -> None:
    entry = get("base.resume_analysis")
    digest = content_hash(entry)
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest == content_hash(entry)
    for field in ("system", "developer", "user_template", "version"):
        changed = replace(entry, **{field: getattr(entry, field) + "x"})
        assert content_hash(changed) != digest
    assert content_hash(replace(entry, id="other.id")) != digest


def test_lock_matches_registry_and_mismatch_is_detected() -> None:
    assert verify_lock()
    on_disk = read_lock()
    assert on_disk == expected_lock()
    assert [record["id"] for record in on_disk] == sorted(
        record["id"] for record in on_disk
    )
    mismatched = [dict(record) for record in on_disk]
    mismatched[0]["sha256"] = "0" * 64
    assert verify_lock(mismatched) is False


def test_templates_contain_no_secrets_or_internal_urls() -> None:
    for entry in list_entries():
        rendered = "\n".join((entry.system, entry.developer, entry.user_template))
        for pattern in FORBIDDEN_TEMPLATE_PATTERNS:
            assert pattern not in rendered
