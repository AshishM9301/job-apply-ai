"""End-to-end AI evaluation CLI (T-013C).

Usage (from ``services/ai/evals``):

    python -m suites.e2e.run --scenarios fixtures/e2e --json

This suite proves the harness with a deterministic mock adapter. It never calls
a model, imports browser tooling, or claims model quality.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import ValidationError

# Importing the package registers the deterministic fake adapters.
from suites.e2e import registry  # noqa: F401
from suites.e2e.registry import get, registered
from suites.e2e.report import build_report, validate_report
from suites.e2e.runner import run_scenarios
from suites.e2e.schema import RawScenario
from suites.e2e.scoring import aggregate, score_case

PROMPT_LOCK = Path(__file__).parents[3] / "src" / "prompts" / "registry.lock.json"


def load_scenarios(directory: Path) -> tuple[list[RawScenario], list[str]]:
    """Load scenarios in deterministic order; duplicate IDs are an error."""
    scenarios: list[RawScenario] = []
    seen: set[str] = set()
    failures: list[str] = []
    for path in sorted(directory.glob("*.json")):
        try:
            scenario = RawScenario.model_validate_json(path.read_text(encoding="utf-8"))
        except (ValidationError, OSError, UnicodeDecodeError, ValueError):
            # Never format, re-raise, or echo the exception: its input_value and
            # file content are untrusted raw scenario text.
            failures.append("E_INVALID_SCENARIO_CORPUS")
            continue
        if scenario.id in seen:
            failures.append("E_DUPLICATE_SCENARIO_ID")
            continue
        seen.add(scenario.id)
        scenarios.append(scenario)
    return scenarios, failures


def _dataset_sha256(directory: Path) -> str:
    payload = b"".join(path.read_bytes() for path in sorted(directory.glob("*.json")))
    return hashlib.sha256(payload).hexdigest()


def _prompt_entries() -> list[dict[str, str]]:
    records: Any = json.loads(PROMPT_LOCK.read_text(encoding="utf-8"))
    return [
        {"id": record["id"], "version": record["version"], "sha256": record["sha256"]}
        for record in sorted(records, key=lambda item: (item["id"], item["version"]))
    ]


def _real_adapters() -> tuple[str, ...]:
    return tuple(
        tool for tool in registered() if getattr(get(tool), "mode", "unknown") == "real"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="suites.e2e.run",
        description="Run the end-to-end AI evaluation scenario corpus.",
    )
    parser.add_argument("--scenarios", default="fixtures/e2e")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--require-real-model", action="store_true")
    args = parser.parse_args(argv)

    directory = Path(args.scenarios)
    if not directory.is_dir():
        print("E_INVALID_SCENARIO_DIR", file=sys.stderr)
        return 2
    scenarios, load_failures = load_scenarios(directory)
    if not scenarios or load_failures:
        # Exactly one deterministic, value-free code per distinct problem.
        codes = sorted(set(load_failures)) or ["E_INVALID_SCENARIO_CORPUS"]
        print(" ".join(codes), file=sys.stderr)
        return 2

    identities = {(item.datasetId, item.datasetVersion) for item in scenarios}
    if len(identities) != 1:
        print("E_MIXED_DATASET_IDENTITY", file=sys.stderr)
        return 2
    dataset_id, dataset_version = sorted(identities)[0]
    splits = {item.split.value for item in scenarios}
    split = sorted(splits)[0] if len(splits) == 1 else "mixed"

    cases = run_scenarios(scenarios)
    scores = [score_case(scenario, case) for scenario, case in zip(scenarios, cases, strict=True)]
    report = build_report(
        dataset_id=dataset_id,
        dataset_version=dataset_version,
        split=split,
        dataset_sha256=_dataset_sha256(directory),
        prompt_entries=_prompt_entries(),
        cases=cases,
        scores=scores,
    )
    failures = validate_report(report)
    if failures:
        print("E_INVALID_REPORT", file=sys.stderr)
        return 2

    if args.require_real_model and not _real_adapters():
        report["notRun"] = ["real_model_e2e"]
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True))
        else:
            print("real_model_e2e: NOT RUN")
        return 1

    ok = all(
        score.passed and case.status == "passed"
        for case, score in zip(cases, scores, strict=True)
    )
    if args.json:
        report["totals"]["aggregate"] = aggregate(scores)
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for case, score in zip(cases, scores, strict=True):
            print(
                f"{case.scenarioId}: status={case.status} passed={score.passed} "
                f"failures={','.join(case.failures)}"
            )
        print(
            f"total={report['totals']['cases']} passed={report['totals']['passed']} "
            f"failed={report['totals']['failed']} ok={ok}"
        )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
