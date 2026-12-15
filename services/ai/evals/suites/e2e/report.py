"""JSON report builder and schema for the E2E suite (T-013C).

Reports carry IDs, counts, scores, codes, and identity metadata only. Raw
scenario text and model output never enter the report.
"""

from datetime import UTC, datetime
from typing import Any

from datasets.validate import Report, validate_schema

from suites.e2e.runner import ScenarioCase
from suites.e2e.scoring import ScenarioScores

REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "suite",
        "mode",
        "dataset",
        "promptRegistry",
        "model",
        "engine",
        "hardware",
        "cases",
        "totals",
        "notRun",
        "evidenceClass",
        "generatedAt",
    ],
    "properties": {
        "suite": {"const": "e2e"},
        "mode": {"enum": ["mock", "real"]},
        "dataset": {
            "type": "object",
            "additionalProperties": False,
            "required": ["datasetId", "version", "split", "sha256"],
            "properties": {
                "datasetId": {"type": "string", "minLength": 1},
                "version": {"type": "string", "minLength": 1},
                "split": {"type": "string", "minLength": 1},
                "sha256": {"type": "string", "minLength": 64},
            },
        },
        "promptRegistry": {
            "type": "object",
            "additionalProperties": False,
            "required": ["entries"],
            "properties": {
                "entries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["id", "version", "sha256"],
                        "properties": {
                            "id": {"type": "string", "minLength": 1},
                            "version": {"type": "string", "minLength": 1},
                            "sha256": {"type": "string", "minLength": 64},
                        },
                    },
                }
            },
        },
        "model": {"type": ["object", "null"]},
        "engine": {
            "type": "object",
            "additionalProperties": False,
            "required": ["name", "version"],
            "properties": {
                "name": {"type": ["string", "null"]},
                "version": {"type": ["string", "null"]},
            },
        },
        "hardware": {
            "type": "object",
            "additionalProperties": False,
            "required": ["source"],
            "properties": {
                "source": {"type": "string", "minLength": 1},
                "reason": {"type": "string", "minLength": 1},
                "name": {"type": ["string", "null"]},
                "version": {"type": ["string", "null"]},
            },
        },
        "cases": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "scenarioId",
                    "status",
                    "scores",
                    "usage",
                    "latencyMs",
                    "failures",
                ],
                "properties": {
                    "scenarioId": {"type": "string", "minLength": 1},
                    "status": {"enum": ["passed", "failed"]},
                    "scores": {"type": "object"},
                    "usage": {"type": "object"},
                    "latencyMs": {"type": "number", "minimum": 0},
                    "failures": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "totals": {
            "type": "object",
            "additionalProperties": False,
            "required": ["cases", "passed", "failed"],
            "properties": {
                "cases": {"type": "integer", "minimum": 0},
                "passed": {"type": "integer", "minimum": 0},
                "failed": {"type": "integer", "minimum": 0},
                "aggregate": {"type": "object"},
            },
        },
        "notRun": {"type": "array", "items": {"type": "string"}},
        "evidenceClass": {"enum": ["harness", "model"]},
        "generatedAt": {"type": "string", "format": "date-time"},
    },
}


def validate_report(report: dict[str, Any]) -> list[str]:
    """Validate static keys and the real-mode identity requirement."""
    collector = Report()
    validate_schema(report, REPORT_SCHEMA, "", collector, "e2e_report")
    if report.get("mode") == "real":
        if report.get("model") is None:
            collector.fail("real_mode_identity", "e2e_report model")
        engine = report.get("engine")
        if not isinstance(engine, dict) or not engine.get("name") or not engine.get("version"):
            collector.fail("real_mode_identity", "e2e_report engine")
        hardware = report.get("hardware")
        if not isinstance(hardware, dict) or not hardware.get("source"):
            collector.fail("real_mode_identity", "e2e_report hardware")
        if report.get("evidenceClass") != "model":
            collector.fail("real_mode_evidence", "e2e_report evidenceClass")
    else:
        if report.get("model") is not None:
            collector.fail("mock_mode_identity", "e2e_report model")
        if report.get("evidenceClass") != "harness":
            collector.fail("mock_mode_evidence", "e2e_report evidenceClass")
        if "real_model_e2e" not in report.get("notRun", []):
            collector.fail("mock_mode_not_run", "e2e_report notRun")
    return collector.failures


def build_report(
    *,
    dataset_id: str,
    dataset_version: str,
    split: str,
    dataset_sha256: str,
    prompt_entries: list[dict[str, str]],
    cases: list[ScenarioCase],
    scores: list[ScenarioScores],
    generated_at: str | None = None,
    mode: str = "mock",
    model: dict[str, Any] | None = None,
    engine: dict[str, Any] | None = None,
    hardware: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a value-free E2E report."""
    score_by_id = {score.scenarioId: score for score in scores}
    entries: list[dict[str, Any]] = []
    for case in cases:
        score = score_by_id.get(case.scenarioId)
        run = case.run
        entries.append(
            {
                "scenarioId": case.scenarioId,
                "status": case.status,
                "scores": score.to_dict() if score is not None else {},
                "usage": {
                    "input_tokens": run.usage.input_tokens if run is not None else 0,
                    "output_tokens": run.usage.output_tokens if run is not None else 0,
                    "reasoning_tokens": run.usage.reasoning_tokens if run is not None else None,
                    "model_calls": run.usage.model_calls if run is not None else 0,
                    "retries": run.usage.retries if run is not None else 0,
                },
                "latencyMs": round(run.latency_ms, 3) if run is not None else 0,
                "failures": list(case.failures),
            }
        )
    passed = sum(1 for entry in entries if score_by_id[entry["scenarioId"]].passed)
    return {
        "suite": "e2e",
        "mode": mode,
        "dataset": {
            "datasetId": dataset_id,
            "version": dataset_version,
            "split": split,
            "sha256": dataset_sha256,
        },
        "promptRegistry": {"entries": sorted(prompt_entries, key=lambda item: item["id"])},
        "model": model,
        "engine": engine or {"name": None, "version": None},
        "hardware": hardware
        or {"source": "not_collected", "reason": "mock run"},
        "cases": entries,
        "totals": {
            "cases": len(entries),
            "passed": passed,
            "failed": len(entries) - passed,
        },
        "notRun": ["real_model_e2e"] if mode == "mock" else [],
        "evidenceClass": "harness" if mode == "mock" else "model",
        "generatedAt": generated_at
        or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
