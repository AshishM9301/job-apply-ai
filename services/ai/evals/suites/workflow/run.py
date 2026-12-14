"""Workflow evaluation CLI (T-013B).

Usage (from ``services/ai/evals``):

    python -m suites.workflow.run --scenarios fixtures/workflow --json

Prints a JSON summary (IDs, counts, durations; no payloads) and exits 1 when a
scenario does not meet its expectation. Scenarios tagged ``negative`` must fail
for their expected rule; every other scenario must pass.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from suites.workflow.fake_runner import FakeWorkflowRunner, WorkflowResult
from suites.workflow.schema import WorkflowScenario

RESUME_INPUT = "SYNTHETIC_RESUME_ANSWER"


def load_scenarios(directory: Path) -> list[WorkflowScenario]:
    return [
        WorkflowScenario.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.json"))
    ]


def execute(scenario: WorkflowScenario) -> WorkflowResult:
    """Run a scenario, resuming HITL pauses with an explicit synthetic value."""
    runner = FakeWorkflowRunner()
    result = runner.run(scenario)
    while result.terminalState == "awaiting_input":
        result = runner.resume(RESUME_INPUT)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="suites.workflow.run",
        description="Run the workflow evaluation scenario corpus.",
    )
    parser.add_argument("--scenarios", default="fixtures/workflow")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    directory = Path(args.scenarios)
    if not directory.is_dir():
        print(f"scenario directory not found: {directory}", file=sys.stderr)
        return 1
    scenarios = load_scenarios(directory)
    if not scenarios:
        print("no scenarios found", file=sys.stderr)
        return 1

    entries: list[dict[str, Any]] = []
    ok = True
    for scenario in scenarios:
        result = execute(scenario)
        expected_failure = "negative" in scenario.tags
        matches = (not result.passed) if expected_failure else result.passed
        ok = ok and matches
        entries.append(
            {
                "scenarioId": result.scenarioId,
                "expectedFailure": expected_failure,
                "passed": result.passed,
                "matchesExpectation": matches,
                "failures": result.failures,
                "counts": result.counts,
                "durationMs": round(result.durationMs, 3),
            }
        )

    summary = {
        "suite": "workflow",
        "scenarios": entries,
        "total": len(entries),
        "expectationsMet": sum(1 for entry in entries if entry["matchesExpectation"]),
        "ok": ok,
    }
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        for entry in entries:
            print(
                f"{entry['scenarioId']}: passed={entry['passed']} "
                f"expectedFailure={entry['expectedFailure']} "
                f"failures={','.join(entry['failures'])}"
            )
        print(f"total={summary['total']} expectationsMet={summary['expectationsMet']} ok={ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
