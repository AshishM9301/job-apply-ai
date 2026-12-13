"""Extended corpus integrity and adapter coverage (T-013A)."""

import json
from pathlib import Path
from typing import Any

from datasets.validate import validate
from evaluators.registry import COMPONENT_ADAPTERS, SECURITY_DATASETS

EVALS_ROOT = Path(__file__).resolve().parents[1]
REGISTRY = EVALS_ROOT / "datasets" / "registry.json"
NEW_DATASETS = (
    "structured_output",
    "questionnaire",
    "gap_identification",
    "resume_generation",
    "routing",
)


def _registered_dataset_ids() -> set[str]:
    registry: dict[str, Any] = json.loads(REGISTRY.read_text(encoding="utf-8"))
    return {entry["datasetId"] for entry in registry["datasets"]}


def test_extended_corpus_validates() -> None:
    report = validate(EVALS_ROOT)
    assert report.failures == []


def test_every_registered_dataset_has_an_adapter_or_is_security() -> None:
    for dataset_id in _registered_dataset_ids():
        assert (
            dataset_id in COMPONENT_ADAPTERS or dataset_id in SECURITY_DATASETS
        ), dataset_id


def test_every_component_adapter_has_a_dataset() -> None:
    registered = _registered_dataset_ids()
    for component in COMPONENT_ADAPTERS:
        assert component in registered, component


def test_new_datasets_have_cards_and_seed_records() -> None:
    registered = _registered_dataset_ids()
    for dataset_id in NEW_DATASETS:
        assert dataset_id in registered
        card_path = EVALS_ROOT / "datasets" / dataset_id / "0.1.0" / "card.json"
        card: dict[str, Any] = json.loads(card_path.read_text(encoding="utf-8"))
        assert card["datasetId"] == dataset_id
        assert card["recordCount"] >= 6
        assert card["labelingGuide"]
        assert card["changeLog"]
