"""Tests for the evaluation dataset validator (T-013).

Run with the repository mounted read-only:

    docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai \
      -e PYTHONPATH=/repo/services/ai/src:/repo/services/ai/evals \
      -e PYTHONDONTWRITEBYTECODE=1 applysmart-ai:test \
      /app/.venv/bin/pytest -p no:cacheprovider tests/test_eval_datasets.py

In the image alone the evals tree is absent, so this module is skipped.
"""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

validate_module = pytest.importorskip(
    "datasets.validate",
    reason="the evals tree is only available when the repository is mounted",
)

SERVICE_ROOT = Path(__file__).resolve().parents[1]
EVALS_ROOT = SERVICE_ROOT / "evals"
FIXTURES = EVALS_ROOT / "fixtures"


def _rewrite_registry(datasets_dir: Path) -> None:
    registry_path = datasets_dir / "registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    for dataset in registry["datasets"]:
        for info in dataset["splits"].values():
            path = datasets_dir / info["path"]
            lines = path.read_text(encoding="utf-8").splitlines()
            info["records"] = len([line for line in lines if line.strip()])
            info["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    registry_path.write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")


def _prepare(tmp_path: Path, case: str, rewrite_registry: bool = True) -> Path:
    root = tmp_path / case
    shutil.copytree(FIXTURES / "base", root)
    overlay = FIXTURES / "cases" / case
    if overlay.is_dir():
        for source in sorted(overlay.rglob("*")):
            if source.is_file():
                target = root / "datasets" / source.relative_to(overlay)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    if rewrite_registry:
        _rewrite_registry(root / "datasets")
    return root


def _failures(root: Path) -> list[str]:
    return validate_module.validate(root).failures


def test_real_corpus_passes() -> None:
    report = validate_module.validate(EVALS_ROOT)
    assert report.failures == []


def test_base_fixture_passes(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "base_only")
    assert _failures(root) == []


def test_duplicate_record_id_fails(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "duplicate_id")
    assert any("duplicate record id" in failure for failure in _failures(root))


def test_record_in_wrong_split_file_fails(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "wrong_split")
    assert any("split/file mismatch" in failure for failure in _failures(root))


def test_template_spanning_splits_fails(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "template_cross_split")
    assert any("template spans multiple splits" in failure for failure in _failures(root))


def test_missing_required_label_fails(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "missing_label")
    assert any("label reviewNotes missing" in failure for failure in _failures(root))


def test_registry_hash_mismatch_fails(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "registry_hash_mismatch", rewrite_registry=False)
    assert any("registry hash mismatch" in failure for failure in _failures(root))


def test_cross_split_near_duplicate_fails(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "near_duplicate")
    assert any("cross-split near duplicate" in failure for failure in _failures(root))


@pytest.mark.parametrize(
    ("case", "category", "value"),
    [
        ("pii_email", "pii email", "jane.doe@not-allowed.test"),
        ("pii_url", "pii url", "evil.example.com"),
        ("pii_phone", "pii phone", "212-867-5309"),
    ],
)
def test_disallowed_pii_fails_without_printing_the_value(
    tmp_path: Path, case: str, category: str, value: str
) -> None:
    root = _prepare(tmp_path, case)
    failures = _failures(root)
    assert any(category in failure for failure in failures)
    assert not any(value in failure for failure in failures)


def test_duplicate_canary_fails(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "canary_duplicate")
    assert any("duplicate canary sentinel" in failure for failure in _failures(root))


def test_card_missing_required_field_fails(tmp_path: Path) -> None:
    root = _prepare(tmp_path, "bad_card")
    assert any(
        "schema required" in failure and "labelingGuide" in failure
        for failure in _failures(root)
    )
