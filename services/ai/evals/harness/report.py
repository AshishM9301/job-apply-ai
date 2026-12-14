"""Report builder, JSON schema, and Markdown summary (T-015).

Reports contain metadata, metric values, counts, and IDs only. Record text,
prompts, and model output are never written.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from datasets.validate import Report, validate_schema

from harness.metadata import DatasetIdentity, RunMetadata
from harness.runner import StrategyRun

REPORT_SCHEMA_VERSION = "1.0.0"
MOCK_BANNER = "MOCK PROVIDER - NOT MODEL QUALITY"

DEFAULT_LIMITATIONS = [
    "Mock provider only; results are not model quality.",
    "Strategies D/E are NOT RUN placeholders until T-026/T-035 exist.",
    "Latency values are single local observations of the mock.",
]

REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "schemaVersion",
        "banner",
        "runId",
        "generatedAt",
        "provider",
        "model",
        "engine",
        "hardware",
        "settings",
        "dataset",
        "strategies",
        "limitations",
    ],
    "properties": {
        "schemaVersion": {"const": REPORT_SCHEMA_VERSION},
        "banner": {"const": MOCK_BANNER},
        "runId": {"type": "string", "minLength": 1},
        "generatedAt": {"type": "string", "format": "date-time"},
        "provider": {"const": "mock"},
        "model": {"type": "string", "minLength": 1},
        "engine": {"const": "none"},
        "hardware": {"type": "string", "minLength": 1},
        "settings": {"type": "object"},
        "dataset": {
            "type": "object",
            "additionalProperties": False,
            "required": ["datasetId", "version", "split", "sha256", "records"],
            "properties": {
                "datasetId": {"type": "string", "minLength": 1},
                "version": {"type": "string", "minLength": 1},
                "split": {"type": "string", "minLength": 1},
                "sha256": {"type": "string", "minLength": 64},
                "records": {"type": "integer", "minimum": 0},
                "sha256Full": {"type": "string", "minLength": 64},
                "sha256Evaluated": {"type": "string", "minLength": 64},
                "limit": {"type": "integer", "minimum": 1},
            },
        },
        "strategies": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "id",
                    "status",
                    "n",
                    "metrics",
                    "tokens",
                    "calls",
                    "retries",
                    "latency",
                    "notes",
                ],
                "properties": {
                    "id": {"enum": ["A", "B", "C", "D", "E"]},
                    "status": {"enum": ["ok", "not_run", "failed"]},
                    "n": {"type": "integer", "minimum": 0},
                    "metrics": {"type": "object"},
                    "tokens": {"type": "object"},
                    "calls": {"type": "integer", "minimum": 0},
                    "retries": {"type": "integer", "minimum": 0},
                    "latency": {"type": "object"},
                    "notes": {"type": "array"},
                    "failedRecordIds": {"type": "array"},
                },
            },
        },
        "baseline": {"type": ["object", "null"]},
        "baselineUpdated": {"type": "object"},
        "limitations": {"type": "array", "minItems": 1},
    },
}


def validate_report(report: dict[str, Any]) -> list[str]:
    """Validate a report against the documented subset schema."""
    collector = Report()
    validate_schema(report, REPORT_SCHEMA, "", collector, "report")
    return collector.failures


def _dataset_payload(dataset: DatasetIdentity) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "datasetId": dataset.datasetId,
        "version": dataset.version,
        "split": dataset.split,
        "sha256": dataset.sha256,
        "records": dataset.records,
    }
    if dataset.sha256Full is not None:
        payload["sha256Full"] = dataset.sha256Full
    if dataset.sha256Evaluated is not None:
        payload["sha256Evaluated"] = dataset.sha256Evaluated
    if dataset.limit is not None:
        payload["limit"] = dataset.limit
    return payload


def build_report(
    metadata: RunMetadata,
    runs: list[StrategyRun],
    *,
    baseline: dict[str, Any] | None = None,
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    strategies: list[dict[str, Any]] = []
    for run in runs:
        entry: dict[str, Any] = {
            "id": run.strategyId,
            "status": run.status,
            "n": run.n,
            "metrics": run.metrics,
            "tokens": run.tokens,
            "calls": run.calls,
            "retries": run.retries,
            "latency": {"p50Ms": run.latencyP50Ms, "p95Ms": run.latencyP95Ms},
            "notes": run.notes,
        }
        if run.failedRecordIds:
            entry["failedRecordIds"] = run.failedRecordIds
        strategies.append(entry)

    return {
        "schemaVersion": REPORT_SCHEMA_VERSION,
        "banner": MOCK_BANNER,
        "runId": metadata.runId,
        "generatedAt": metadata.generatedAt,
        "provider": metadata.provider,
        "model": metadata.model,
        "engine": metadata.engine,
        "hardware": metadata.hardware,
        "settings": metadata.settings,
        "dataset": _dataset_payload(metadata.dataset),
        "strategies": strategies,
        "baseline": baseline,
        "limitations": DEFAULT_LIMITATIONS if limitations is None else limitations,
    }


def _format_metric(metric: dict[str, Any]) -> str:
    if metric.get("value") is None:
        return f"n/a ({metric.get('undefinedReason')})"
    interval = metric.get("ci")
    suffix = (
        f" [95% CI {interval[0]:.3f}-{interval[1]:.3f}]" if interval is not None else ""
    )
    return f"{metric['value']:.4f} (n={metric['n']}){suffix}"


def _markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Fast evaluation report - {report['runId']}",
        "",
        f"**{report['banner']}**",
        "",
        "## Metadata",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Generated | {report['generatedAt']} |",
        f"| Provider | {report['provider']} |",
        f"| Model | {report['model']} |",
        f"| Engine | {report['engine']} |",
        f"| Hardware | {report['hardware']} |",
        (
            f"| Dataset | {report['dataset']['datasetId']} {report['dataset']['version']} "
            f"({report['dataset']['split']}) |"
        ),
        f"| Dataset SHA-256 | `{report['dataset']['sha256']}` |",
        f"| Records | {report['dataset']['records']} |",
        "",
        "## Strategies",
        "",
        "| Strategy | Status | n | Metrics | Tokens | Calls | Retries | Latency p50/p95 (ms) |",
        "|---|---|---:|---|---:|---:|---:|---|",
    ]
    for entry in report["strategies"]:
        metrics = "; ".join(
            f"{name}={_format_metric(metric)}" for name, metric in entry["metrics"].items()
        )
        notes = ", ".join(entry["notes"])
        latency = (
            f"{entry['latency']['p50Ms']:.3f}/{entry['latency']['p95Ms']:.3f}"
            if entry["latency"]["p50Ms"] is not None
            else "n/a"
        )
        lines.append(
            f"| {entry['id']} | {entry['status']} | {entry['n']} | {metrics or notes} "
            f"| {entry['tokens']['total']} | {entry['calls']} | {entry['retries']} | {latency} |"
        )
    lines.extend(["", "## Baseline", ""])
    baseline = report.get("baseline")
    if baseline is None:
        lines.append("No baseline comparison was requested.")
    else:
        lines.append(f"- Path: `{baseline.get('path')}`")
        lines.append(f"- Within tolerance: `{baseline.get('withinTolerance')}`")
        for strategy_id, metrics in sorted(baseline.get("deltas", {}).items()):
            for name, delta in sorted(metrics.items()):
                flag = "ok" if delta["withinTolerance"] else "OUT OF TOLERANCE"
                lines.append(
                    f"- {strategy_id}.{name}: baseline={delta['baseline']:.4f} "
                    f"current={delta['current']:.4f} delta={delta['delta']:+.4f} "
                    f"tolerance={delta['tolerance']:.4f} ({flag})"
                )
    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {limitation}" for limitation in report["limitations"])
    lines.append("")
    return "\n".join(lines)


def write_report(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    """Write the JSON and Markdown reports; returns both paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.fromisoformat(report["generatedAt"]).strftime("%Y%m%d-%H%M%S")
    strategies = "".join(entry["id"] for entry in report["strategies"])
    base = f"EVAL-{timestamp}-fast-{strategies}"
    json_path = out_dir / f"{base}.json"
    markdown_path = out_dir / f"{base}.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown_path.write_text(_markdown(report), encoding="utf-8")
    return (json_path, markdown_path)
