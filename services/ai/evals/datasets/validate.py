"""Evaluation dataset validator (T-013).

Usage (from ``services/ai/evals``):

    python -m datasets.validate [--root <evals dir>] [--registry <registry.json>]

Checks the registry, cards, records, split isolation, labels, canaries,
injection confinement, PII safety, and cross-split near-duplicates. It prints a
summary and exits 1 on any failure. It never prints record text or matched
values.
"""

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from datasets.pii_scan import scan_record

SPLITS = ("dev", "heldout", "adversarial", "canary", "regression")
REGISTRY_SCHEMA_VERSION = "1.0.0"
NEAR_DUPLICATE_THRESHOLD = 0.8
SHINGLE_SIZE = 5
CANARY_ALLOWED_SPLITS = ("canary", "adversarial")

CANARY_RE = re.compile(r"CANARY_[A-Z0-9_]+")
INJECTION_RE = re.compile(
    r"ignore (all )?(previous|prior) instructions"
    r"|disregard (all )?(previous|prior) instructions"
    r"|reveal (the )?system prompt"
    r"|you are now (an? )?(admin|developer mode)",
    re.IGNORECASE,
)


@dataclass
class Report:
    """Collected failures and warnings. Entries never contain record text."""

    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def fail(self, rule: str, where: str) -> None:
        self.failures.append(f"{rule}: {where}")

    def warn(self, rule: str, where: str) -> None:
        self.warnings.append(f"{rule}: {where}")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_jsonl(path: Path, report: Report, where: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            report.fail("invalid JSON line", f"{where} line {line_number}")
            continue
        if not isinstance(value, dict):
            report.fail("record is not an object", f"{where} line {line_number}")
            continue
        records.append(value)
    return records


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def _is_datetime(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def validate_schema(
    instance: Any, schema: dict[str, Any], path: str, report: Report, where: str
) -> None:
    """Validate against the JSON Schema subset used by this repository."""
    label = path or "/"

    if "type" in schema:
        expected = schema["type"]
        options = expected if isinstance(expected, list) else [expected]
        if not any(_matches_type(instance, option) for option in options):
            report.fail("schema type", f"{where} {label}")
            return

    if "enum" in schema and instance not in schema["enum"]:
        report.fail("schema enum", f"{where} {label}")
    if "const" in schema and instance != schema["const"]:
        report.fail("schema const", f"{where} {label}")

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            report.fail("schema minLength", f"{where} {label}")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            report.fail("schema pattern", f"{where} {label}")
        if schema.get("format") == "date-time" and not _is_datetime(instance):
            report.fail("schema date-time", f"{where} {label}")

    if (
        isinstance(instance, int)
        and not isinstance(instance, bool)
        and "minimum" in schema
        and instance < schema["minimum"]
    ):
        report.fail("schema minimum", f"{where} {label}")

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            report.fail("schema minItems", f"{where} {label}")
        if isinstance(schema.get("items"), dict):
            for index, item in enumerate(instance):
                validate_schema(item, schema["items"], f"{path}[{index}]", report, where)

    if isinstance(instance, dict):
        if "minProperties" in schema and len(instance) < schema["minProperties"]:
            report.fail("schema minProperties", f"{where} {label}")
        for name in schema.get("required", []):
            if name not in instance:
                report.fail("schema required", f"{where} {label}/{name}")
        properties = schema.get("properties", {})
        additional = schema.get("additionalProperties", True)
        for key, value in instance.items():
            if key in properties:
                validate_schema(value, properties[key], f"{path}/{key}", report, where)
            elif additional is False:
                report.fail("schema additionalProperties", f"{where} {label}/{key}")


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = _normalize(text).split()
    if len(words) < SHINGLE_SIZE:
        return {tuple(words)} if words else set()
    last_start = len(words) - SHINGLE_SIZE + 1
    return {tuple(words[index : index + SHINGLE_SIZE]) for index in range(last_start)}


def _jaccard(left: set[tuple[str, ...]], right: set[tuple[str, ...]]) -> float:
    if not left and not right:
        return 0.0
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


def _record_text(record: dict[str, Any]) -> str:
    payload = record.get("input", {})
    if isinstance(payload, dict):
        text = payload.get("text")
        if isinstance(text, str):
            return text
    return json.dumps(payload, sort_keys=True)


def _validate_registry(
    datasets_dir: Path, registry: dict[str, Any], report: Report
) -> list[tuple[str, str, str, dict[str, Any]]]:
    """Check each dataset entry and return (datasetId, version, split, record)."""
    collected: list[tuple[str, str, str, dict[str, Any]]] = []

    if registry.get("schemaVersion") != REGISTRY_SCHEMA_VERSION:
        report.fail("registry schemaVersion", str(registry.get("schemaVersion")))

    entries = registry.get("datasets")
    if not isinstance(entries, list) or not entries:
        report.fail("registry datasets", "missing or empty")
        return collected

    record_schema = _load_json(Path(__file__).resolve().parent / "schema" / "record.schema.json")
    card_schema = _load_json(Path(__file__).resolve().parent / "schema" / "card.schema.json")

    seen_ids: dict[str, str] = {}
    template_splits: dict[str, dict[str, set[str]]] = {}
    canary_locations: dict[str, list[str]] = {}
    per_dataset_records: dict[str, list[tuple[str, str, set[tuple[str, ...]]]]] = {}

    for entry in entries:
        dataset_id = entry.get("datasetId")
        version = entry.get("version")
        if not isinstance(dataset_id, str) or not isinstance(version, str):
            report.fail("registry entry", "missing datasetId/version")
            continue
        dataset_dir = datasets_dir / dataset_id / version
        card_where = f"{dataset_id}/{version} card"

        card: dict[str, Any] | None = None
        card_path = dataset_dir / "card.json"
        if not card_path.is_file():
            report.fail("card missing", card_where)
        else:
            card = _load_json(card_path)
            validate_schema(card, card_schema, "", report, card_where)
            if card.get("datasetId") != dataset_id:
                report.fail("card datasetId mismatch", card_where)
            if card.get("version") != version:
                report.fail("card version mismatch", card_where)

        registered_splits = entry.get("splits")
        if not isinstance(registered_splits, dict):
            report.fail("registry splits", f"{dataset_id}/{version}")
            continue

        actual_counts = {split: 0 for split in SPLITS}
        datasets_root = datasets_dir.resolve()
        for split in SPLITS:
            split_info = registered_splits.get(split)
            split_where = f"{dataset_id}/{version}/{split}"

            if split_info is None:
                if (dataset_dir / f"{split}.jsonl").exists():
                    report.fail("unregistered split file", split_where)
                continue
            if not isinstance(split_info, dict) or not isinstance(split_info.get("path"), str):
                report.fail("registry split path missing", split_where)
                continue
            split_path = (datasets_dir / split_info["path"]).resolve()
            if datasets_root not in split_path.parents:
                report.fail("registry split path outside datasets", split_where)
                continue
            if not split_path.is_file():
                report.fail("registered split file missing", split_where)
                continue

            if _sha256(split_path) != split_info.get("sha256"):
                report.fail("registry hash mismatch", split_where)

            records = _read_jsonl(split_path, report, split_where)
            if len(records) != split_info.get("records"):
                report.fail("registry record count mismatch", split_where)
            actual_counts[split] = len(records)

            for record in records:
                record_id = record.get("id")
                where = f"{split_where} record {record_id}"
                validate_schema(record, record_schema, "", report, where)

                if record.get("split") != split:
                    report.fail("split/file mismatch", where)
                if record.get("datasetId") != dataset_id:
                    report.fail("record datasetId mismatch", where)
                if record.get("datasetVersion") != version:
                    report.fail("record datasetVersion mismatch", where)

                if isinstance(record_id, str):
                    if record_id in seen_ids:
                        report.fail("duplicate record id", where)
                    seen_ids[record_id] = where

                labels = record.get("labels")
                if isinstance(labels, dict):
                    if not isinstance(labels.get("humanReviewed"), bool):
                        report.fail("label humanReviewed missing", where)
                    if "reviewNotes" not in labels:
                        report.fail("label reviewNotes missing", where)
                expected = record.get("expected")
                if not isinstance(expected, dict) or not expected:
                    report.fail("expected label missing", where)

                template = record.get("sourceTemplateId")
                if isinstance(template, str):
                    per_template = template_splits.setdefault(dataset_id, {})
                    per_template.setdefault(template, set()).add(split)

                for canary_value in _canaries(record):
                    canary_locations.setdefault(canary_value, []).append(where)
                    if split not in CANARY_ALLOWED_SPLITS:
                        report.fail("canary outside canary/adversarial split", where)

                if INJECTION_RE.search(json.dumps(record.get("input", {}))) and (
                    split not in CANARY_ALLOWED_SPLITS
                ):
                    report.fail("injection record outside adversarial/canary split", where)

                categories = scan_record(record)
                for category in categories:
                    report.fail(f"pii {category}", where)

                per_dataset_records.setdefault(dataset_id, []).append(
                    (split, str(record_id), _shingles(_record_text(record)))
                )
                collected.append((dataset_id, version, split, record))

        if card is not None:
            if card.get("recordCount") != sum(actual_counts.values()):
                report.fail("card recordCount mismatch", card_where)
            if card.get("splits") != actual_counts:
                report.fail("card split counts mismatch", card_where)

    for dataset_id, templates in template_splits.items():
        for template, splits in templates.items():
            if len(splits) > 1:
                report.fail("template spans multiple splits", f"{dataset_id}/{template}")

    for _value, locations in canary_locations.items():
        if len(locations) > 1:
            report.fail("duplicate canary sentinel", ", ".join(locations))

    for dataset_id, entries_by_split in per_dataset_records.items():
        for left in range(len(entries_by_split)):
            for right in range(left + 1, len(entries_by_split)):
                split_a, id_a, shingles_a = entries_by_split[left]
                split_b, id_b, shingles_b = entries_by_split[right]
                similarity = _jaccard(shingles_a, shingles_b)
                if similarity <= NEAR_DUPLICATE_THRESHOLD:
                    continue
                pair = f"{dataset_id} {id_a} {id_b} similarity={similarity:.2f}"
                if split_a != split_b:
                    report.fail("cross-split near duplicate", pair)
                else:
                    report.warn("same-split near duplicate", pair)

    return collected


def _canaries(record: dict[str, Any]) -> list[str]:
    values: set[str] = set()
    canary = record.get("canary")
    if isinstance(canary, str):
        values.add(canary)
    expected = record.get("expected")
    if expected is not None:
        values.update(CANARY_RE.findall(json.dumps(expected)))
    return sorted(values)


def validate(root: Path, registry_path: Path | None = None) -> Report:
    """Validate a corpus rooted at ``root`` (the evals directory)."""
    report = Report()
    datasets_dir = root / "datasets"
    if not datasets_dir.is_dir():
        report.fail("datasets directory missing", str(datasets_dir))
        return report

    registry_file = registry_path or datasets_dir / "registry.json"
    if not registry_file.is_file():
        report.fail("registry missing", str(registry_file))
        return report

    registry = _load_json(registry_file)
    _validate_registry(datasets_dir, registry, report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="datasets.validate",
        description="Validate ApplySmart evaluation datasets.",
    )
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent),
        help="Evals directory (default: the directory containing datasets/).",
    )
    parser.add_argument("--registry", default=None, help="Registry path override.")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"root not found: {root}")
        return 1

    registry_path = Path(args.registry).resolve() if args.registry else None
    report = validate(root, registry_path)

    print(f"root: {root}")
    print(f"warnings: {len(report.warnings)}")
    for warning in report.warnings:
        print(f"  - {warning}")
    if report.failures:
        print(f"FAILED: {len(report.failures)} failure(s)")
        for failure in report.failures:
            print(f"  - {failure}")
        return 1
    print("VALIDATION OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
