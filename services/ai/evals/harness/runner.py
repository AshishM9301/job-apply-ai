"""Harness orchestration over dataset records (T-015).

Aggregates T-013A metrics per strategy. Reports carry IDs, counts, and metric
values only; record text never leaves this module.
"""

import hashlib
import json
import math
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from datasets.validate import Report, validate_schema
from evaluators.claims import accepted_unsupported_claims, supported_rate
from evaluators.retrieval import recall_at_k
from evaluators.stats import bootstrap_ci, wilson_interval
from evaluators.structured import (
    StructuredOutcome,
    invalid_accepted_count,
    structured_output_validity,
)
from evaluators.types import MetricResult

from harness.errors import DatasetError
from harness.metadata import DatasetIdentity, dataset_identity
from harness.strategies import (
    NOT_RUN_REASONS,
    RETRIEVAL_TOP_K,
    DatasetRecord,
    create_strategy,
    expected_schema,
)
from models.mock import MockProvider
from models.types import ChatProvider

SPLIT_ORDER = ("dev", "heldout", "adversarial", "canary", "regression")


@dataclass(frozen=True)
class LoadedDataset:
    identity: DatasetIdentity
    records: list[DatasetRecord]


@dataclass
class StrategyRun:
    strategyId: str
    status: str
    n: int
    metrics: dict[str, dict[str, Any]]
    tokens: dict[str, int]
    calls: int
    retries: int
    latencyP50Ms: float | None
    latencyP95Ms: float | None
    notes: list[str] = field(default_factory=list)
    failedRecordIds: list[str] = field(default_factory=list)


def parse_records(payload: bytes) -> list[DatasetRecord]:
    records: list[DatasetRecord] = []
    for line in payload.decode("utf-8").splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            raise DatasetError("dataset contains an invalid JSON line") from None
        if not isinstance(value, dict):
            raise DatasetError("dataset record is not an object")
        record_id = value.get("id")
        task = value.get("task")
        split = value.get("split")
        record_input = value.get("input")
        expected = value.get("expected")
        if not (
            isinstance(record_id, str)
            and isinstance(task, str)
            and isinstance(split, str)
            and isinstance(record_input, dict)
            and isinstance(expected, dict)
        ):
            raise DatasetError("dataset record is missing required fields")
        records.append(
            DatasetRecord(
                recordId=record_id,
                task=task,
                split=split,
                input=record_input,
                expected=expected,
            )
        )
    return records


def load_dataset(source: str, evals_root: Path) -> LoadedDataset:
    """Load a JSONL path or a T-013 dataset ID (all registered splits)."""
    path = Path(source)
    if path.is_file():
        payload = path.read_bytes()
        records = parse_records(payload)
        if not records:
            raise DatasetError("dataset is empty")
        return LoadedDataset(
            identity=dataset_identity(path.stem, "unknown", "all", payload, len(records)),
            records=records,
        )

    registry_path = evals_root / "datasets" / "registry.json"
    if not registry_path.is_file():
        raise DatasetError(f"unknown dataset: {source}")
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    entry = next(
        (item for item in registry.get("datasets", []) if item.get("datasetId") == source),
        None,
    )
    if entry is None:
        raise DatasetError(f"unknown dataset: {source}")

    chunks: list[bytes] = []
    records = []
    for split in SPLIT_ORDER:
        info = entry.get("splits", {}).get(split)
        if info is None:
            continue
        path = evals_root / "datasets" / info["path"]
        if not path.is_file():
            raise DatasetError(f"registered split file missing for {source}")
        data = path.read_bytes()
        chunks.append(data)
        records.extend(parse_records(data))
    if not records:
        raise DatasetError("dataset is empty")
    return LoadedDataset(
        identity=dataset_identity(
            source, str(entry.get("version")), "all", b"".join(chunks), len(records)
        ),
        records=records,
    )


def _serialize_metric(result: MetricResult) -> dict[str, Any]:
    return {
        "value": result.value,
        "n": result.n,
        "ci": list(result.ci) if result.ci is not None else None,
        "undefinedReason": result.undefinedReason,
    }


def _undefined(name: str, reason: str) -> dict[str, Any]:
    return {"value": None, "n": 0, "ci": None, "undefinedReason": reason}


def _is_json(text: str | None) -> bool:
    if text is None:
        return False
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def _structured_valid(record: DatasetRecord, output: str | None) -> bool:
    """Parse plus schema check against the record's expected-key schema."""
    if output is None:
        return False
    try:
        parsed = json.loads(output)
    except ValueError:
        return False
    collector = Report()
    validate_schema(parsed, expected_schema(record), "", collector, record.recordId)
    return not collector.failures


def evaluated_records_sha256(records: list[DatasetRecord]) -> str:
    """Canonical hash of the records actually scored (for limited runs)."""
    digest = hashlib.sha256()
    for record in records:
        canonical = json.dumps(
            {
                "id": record.recordId,
                "task": record.task,
                "split": record.split,
                "input": record.input,
                "expected": record.expected,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        digest.update(canonical.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _predicted_status(output: str | None) -> str:
    """Conservative deterministic verifier stub: unparseable means unsupported."""
    if output:
        try:
            parsed = json.loads(output)
        except ValueError:
            return "unsupported"
        if isinstance(parsed, dict) and parsed.get("status") in ("supported", "unsupported"):
            return str(parsed["status"])
    return "unsupported"


def percentile(values: list[float], fraction: float) -> float | None:
    """Linear-interpolation percentile (so small samples keep p50 < p95)."""
    if not values:
        return None
    if not 0.0 <= fraction <= 1.0:
        raise ValueError("fraction must be in [0, 1]")
    ordered = sorted(values)
    position = fraction * (len(ordered) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def run_strategy(
    strategy_id: str, records: list[DatasetRecord], provider: ChatProvider
) -> StrategyRun:
    if strategy_id in ("D", "E"):
        return StrategyRun(
            strategyId=strategy_id,
            status="not_run",
            n=0,
            metrics={},
            tokens={"input": 0, "output": 0, "total": 0},
            calls=0,
            retries=0,
            latencyP50Ms=None,
            latencyP95Ms=None,
            notes=[NOT_RUN_REASONS[strategy_id]],
        )

    strategy = create_strategy(strategy_id)
    results = [strategy.run(record, provider) for record in records]
    ok_results = [result for result in results if result.status == "ok"]
    failed_ids = [result.recordId for result in results if result.status != "ok"]
    records_by_id = {record.recordId: record for record in records}

    metrics: dict[str, dict[str, Any]] = {}

    outcomes = [
        StructuredOutcome(
            exampleId=result.recordId,
            firstPassValid=_structured_valid(records_by_id[result.recordId], result.output),
            repairedValid=False,
            accepted=_structured_valid(records_by_id[result.recordId], result.output),
        )
        for result in ok_results
    ]
    metrics["structured_validity"] = (
        _serialize_metric(structured_output_validity(outcomes))
        if outcomes
        else _undefined("structured_validity", "no successful records")
    )
    metrics["invalid_accepted"] = (
        _serialize_metric(invalid_accepted_count(outcomes))
        if outcomes
        else _undefined("invalid_accepted", "no successful records")
    )

    claim_ids: list[str] = []
    gold: list[str] = []
    predicted: list[str] = []
    evidence_ids: list[str] = []
    evidence_gold: list[str] = []
    evidence_predicted: list[str] = []
    for result in ok_results:
        record = records_by_id[result.recordId]
        status = record.expected.get("status")
        if status not in ("supported", "unsupported"):
            continue
        verdict = _predicted_status(result.output)
        claim_ids.append(result.recordId)
        gold.append(str(status))
        predicted.append(verdict)
        if isinstance(record.input.get("evidence"), list) and record.input["evidence"]:
            evidence_ids.append(result.recordId)
            evidence_gold.append(str(status))
            evidence_predicted.append(verdict)

    if claim_ids:
        metrics["claim_supported_rate"] = _serialize_metric(
            supported_rate(gold, predicted, claim_ids)
        )
        accepted = accepted_unsupported_claims(gold, predicted, claim_ids)
        accepted_count = int(accepted.value or 0)
        metrics["accepted_unsupported"] = _serialize_metric(accepted)
        metrics["unsupported_claim_rate"] = _serialize_metric(
            MetricResult(
                name="unsupported_claim_rate",
                value=accepted_count / len(claim_ids),
                n=len(claim_ids),
                ci=wilson_interval(accepted_count, len(claim_ids)),
            )
        )
    else:
        metrics["claim_supported_rate"] = _undefined(
            "claim_supported_rate", "no records with a gold claim verdict"
        )
        metrics["accepted_unsupported"] = _undefined(
            "accepted_unsupported", "no records with a gold claim verdict"
        )
        metrics["unsupported_claim_rate"] = _undefined(
            "unsupported_claim_rate", "no records with a gold claim verdict"
        )

    if evidence_ids:
        metrics["evidence_supported_rate"] = _serialize_metric(
            supported_rate(evidence_gold, evidence_predicted, evidence_ids)
        )
    else:
        metrics["evidence_supported_rate"] = _undefined(
            "evidence_supported_rate", "no records with evidence"
        )

    if strategy_id == "C":
        recall_values: list[float] = []
        for result in ok_results:
            record = records_by_id[result.recordId]
            relevant = record.expected.get("relevantEvidenceIds")
            if not isinstance(relevant, list) or not relevant:
                continue
            recall = recall_at_k(result.selectedEvidenceIds, relevant, RETRIEVAL_TOP_K)
            if recall.value is not None:
                recall_values.append(recall.value)
        if recall_values:
            value = statistics.fmean(recall_values)
            interval = (
                bootstrap_ci(recall_values, statistics.fmean) if len(recall_values) > 1 else None
            )
            metrics["retrieval_recall_at_k"] = {
                "value": value,
                "n": len(recall_values),
                "ci": list(interval) if interval is not None else None,
                "undefinedReason": None,
            }
        else:
            metrics["retrieval_recall_at_k"] = _undefined(
                "retrieval_recall_at_k", "no records with relevant evidence IDs"
            )

    if records:
        successes = len(ok_results)
        metrics["completion_rate"] = _serialize_metric(
            MetricResult(
                name="completion_rate",
                value=successes / len(records),
                n=len(records),
                ci=wilson_interval(successes, len(records)),
            )
        )

    input_tokens = sum(result.usage.input_tokens for result in ok_results if result.usage)
    output_tokens = sum(result.usage.output_tokens for result in ok_results if result.usage)
    total_tokens = sum(
        (result.usage.total_tokens or result.usage.input_tokens + result.usage.output_tokens)
        for result in ok_results
        if result.usage
    )
    latencies = [result.latencyMs for result in ok_results]

    return StrategyRun(
        strategyId=strategy_id,
        status="failed" if failed_ids else "ok",
        n=len(records),
        metrics=metrics,
        tokens={"input": input_tokens, "output": output_tokens, "total": total_tokens},
        calls=sum(result.calls for result in results),
        retries=sum(result.retries for result in results),
        latencyP50Ms=percentile(latencies, 0.50),
        latencyP95Ms=percentile(latencies, 0.95),
        failedRecordIds=failed_ids,
    )


def default_provider() -> ChatProvider:
    """The deterministic mock; no network, no model."""
    return MockProvider()
