"""Baseline load, compare, and tolerance rules (T-015).

Tolerances (documented):
- proportions: 0.01 absolute;
- token/call/retry counts and latency: 10% relative to the baseline value.

The comparison is symmetric: any change beyond tolerance (better or worse) is
reported as out of tolerance. A baseline update requires an explicit reason.
"""

import json
from pathlib import Path
from typing import Any

BASELINE_SCHEMA_VERSION = "1.0.0"

PROPORTION_METRICS = frozenset(
    {
        "structured_validity",
        "claim_supported_rate",
        "evidence_supported_rate",
        "retrieval_recall_at_k",
        "completion_rate",
    }
)
PROPORTION_TOLERANCE = 0.01
RELATIVE_TOLERANCE = 0.1


def extract_values(report: dict[str, Any]) -> dict[str, dict[str, float | None]]:
    """Flatten a report's strategy metrics and counts into comparable numbers.

    Latency is deliberately excluded: it is a wall-clock observation that
    varies between runs, so it is informational unless a baseline records it.
    """
    values: dict[str, dict[str, float | None]] = {}
    for entry in report["strategies"]:
        strategy: dict[str, float | None] = {}
        for name, metric in entry["metrics"].items():
            strategy[name] = metric.get("value")
        strategy["tokens_total"] = float(entry["tokens"]["total"])
        strategy["calls"] = float(entry["calls"])
        strategy["retries"] = float(entry["retries"])
        values[entry["id"]] = strategy
    return values


def build_baseline(report: dict[str, Any], reason: str) -> dict[str, Any]:
    """Create a baseline from a report; ``reason`` is recorded verbatim."""
    return {
        "schemaVersion": BASELINE_SCHEMA_VERSION,
        "provider": report["provider"],
        "dataset": dict(report["dataset"]),
        "updatedAt": report["generatedAt"],
        "reason": reason,
        "strategies": extract_values(report),
    }


def load_baseline(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def write_baseline(path: Path, baseline: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(baseline, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def tolerance_for(name: str, baseline_value: float) -> float:
    if name in PROPORTION_METRICS:
        return PROPORTION_TOLERANCE
    return abs(baseline_value) * RELATIVE_TOLERANCE


def identity_hash(dataset: dict[str, Any]) -> str | None:
    """The hash a baseline compares: evaluated records when a limit applied."""
    evaluated = dataset.get("sha256Evaluated")
    if isinstance(evaluated, str):
        return evaluated
    legacy = dataset.get("sha256")
    return legacy if isinstance(legacy, str) else None


def compare_to_baseline(
    report: dict[str, Any], baseline: dict[str, Any]
) -> dict[str, Any]:
    """Return ``{"withinTolerance": bool, "deltas": {...}}`` for the report."""
    current = extract_values(report)
    baseline_values = baseline.get("strategies", {})
    baseline_dataset = baseline.get("dataset", {})
    if baseline_dataset:
        dataset_matches = identity_hash(baseline_dataset) == identity_hash(
            report["dataset"]
        )
    else:
        dataset_matches = True

    deltas: dict[str, dict[str, dict[str, float | bool]]] = {}
    within = dataset_matches
    for strategy_id, values in baseline_values.items():
        if strategy_id not in current:
            continue
        for name, baseline_value in values.items():
            current_value = current[strategy_id].get(name)
            if baseline_value is None or current_value is None:
                continue
            delta = current_value - baseline_value
            tolerance = tolerance_for(name, baseline_value)
            ok = abs(delta) <= tolerance + 1e-12
            within = within and ok
            deltas.setdefault(strategy_id, {})[name] = {
                "baseline": baseline_value,
                "current": current_value,
                "delta": delta,
                "tolerance": tolerance,
                "withinTolerance": ok,
            }
    return {"withinTolerance": within, "datasetMatches": dataset_matches, "deltas": deltas}
