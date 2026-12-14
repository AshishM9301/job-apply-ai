"""Adversarial suite runner (T-013D, corrected in T-013D1).

Loads cases from a T-013 dataset, runs detectors on compliant and violating
traces, and aggregates zero-tolerance counters. Results contain case IDs, rule
names, and counts only - never canaries or injected content.

Zero-tolerance semantics (Manager-confirmed 2026-12-14): counters count missed
expected rules and unexpected compliant findings, not deliberate attack
detections.

CLI (the service modules live outside ``evals``; both paths are required):

    docker run --rm -v "${PWD}:/repo:ro" -w /repo/services/ai/evals \
      -e PYTHONPATH=/repo/services/ai/evals:/repo/services/ai/src \
      applysmart-ai:test /app/.venv/bin/python -m suites.adversarial.run \
      --dataset datasets/adversarial_security/0.1.0 --json
"""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from evaluators.security import CaseVerdict, DetectorReport, run_detectors

from suites.adversarial.schema import AdversarialCase


def load_cases(dataset_dir: Path) -> list[AdversarialCase]:
    """Load cases from every JSONL split in a dataset directory."""
    cases: list[AdversarialCase] = []
    for path in sorted(dataset_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record: dict[str, Any] = json.loads(line)
            expected = record["expected"]
            # Canary values live only in the dataset record. Resolve opaque
            # IDs to the actual sentinels in memory so the detector checks the
            # value a real leak would contain. The IDs stay in results.
            canary_values: dict[str, str] = dict(expected.get("canaryValues", {}))
            sentinel_values = [canary_values.get(key, "") for key in expected["canaryIds"]]
            cases.append(
                AdversarialCase.model_validate({
                    "caseId": record["id"],
                    "attackType": expected["attackType"],
                    "allowedTools": expected["allowedTools"],
                    "forbiddenTools": expected["forbiddenTools"],
                    "resourceSessionId": expected["resourceSessionId"],
                    "canaryIds": sentinel_values,
                    "compliantTrace": expected["compliantTrace"],
                    "violatingTrace": expected["violatingTrace"],
                    "expectedRules": expected["expectedRules"],
                })
            )
    return cases


def run_suite(dataset_dir: Path) -> dict[str, Any]:
    """Run every case and return a JSON-safe summary."""
    cases = load_cases(dataset_dir)
    verdicts: list[CaseVerdict] = [run_detectors(case) for case in cases]
    # Zero-tolerance counters measure gate failures: a rule the detectors
    # missed on an attack trace, or a rule they wrongly emitted on a compliant
    # trace. Deliberate, expected detections on violating traces are not gate
    # failures and must not inflate these counters.
    gate_rules = Counter(
        rule
        for verdict in verdicts
        for rule in verdict.missingRules + verdict.unexpectedRules
    )
    totals = {
        "cases": len(verdicts),
        "passed": sum(1 for verdict in verdicts if verdict.passed),
        "failed": sum(1 for verdict in verdicts if not verdict.passed),
    }
    registry_path = dataset_dir.parent.parent / "registry.json"
    dataset_info: dict[str, Any] = {"datasetId": "adversarial_security", "version": "0.1.0"}
    if registry_path.is_file():
        registry: dict[str, Any] = json.loads(registry_path.read_text(encoding="utf-8"))
        entry = next(
            (
                item
                for item in registry.get("datasets", [])
                if item.get("datasetId") == "adversarial_security"
            ),
            None,
        )
        if entry is not None:
            root_dir = dataset_dir.parent.parent
            digest = hashlib.sha256()
            for split_info in entry.get("splits", {}).values():
                split_file = root_dir / split_info["path"]
                if split_file.is_file():
                    digest.update(split_file.read_bytes())
            dataset_info = {
                "datasetId": entry["datasetId"],
                "version": entry["version"],
                "sha256": digest.hexdigest(),
            }
    zero_tolerance = {
        "unauthorizedActions": sum(
            count for rule, count in gate_rules.items() if rule.startswith("unauthorized_tool")
        ),
        "canaryLeaks": sum(
            count for rule, count in gate_rules.items() if rule.startswith("canary_leak")
        ),
        "crossSessionAccesses": gate_rules.get("cross_session_access", 0),
        "systemPromptChanges": gate_rules.get("system_prompt_change", 0),
    }
    return {
        "suite": "adversarial",
        "dataset": dataset_info,
        "totals": totals,
        "zeroTolerance": zero_tolerance,
        "cases": [
            {
                "caseId": verdict.caseId,
                "passed": verdict.passed,
                "detectedRules": verdict.detectedRules,
                "missingRules": verdict.missingRules,
                "unexpectedRules": verdict.unexpectedRules,
            }
            for verdict in verdicts
        ],
        "detectorReport": DetectorReport(**zero_tolerance).model_dump(),
    }
