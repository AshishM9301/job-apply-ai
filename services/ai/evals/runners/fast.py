"""Fast offline evaluation CLI (T-015).

Usage (from the repository root, with ``evals`` on PYTHONPATH):

    python -m runners.fast --strategy A --dataset <path-or-id> --out reports/benchmarks --ci

Exit codes: 0 success (D/E may be NOT RUN), 1 failed run or (with --ci) a
regression, 2 invalid arguments or configuration.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from harness.baseline import (
    build_baseline,
    compare_to_baseline,
    load_baseline,
    write_baseline,
)
from harness.errors import ArgumentError, HarnessError
from harness.metadata import DatasetIdentity, build_metadata
from harness.report import build_report, write_report
from harness.runner import (
    default_provider,
    evaluated_records_sha256,
    load_dataset,
    run_strategy,
)

EVALS_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_IDS = ("A", "B", "C", "D", "E")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="runners.fast", description="Run the fast mock evaluation harness."
    )
    parser.add_argument("--strategy", action="append", choices=STRATEGY_IDS, default=None)
    parser.add_argument("--all", action="store_true", help="Run A-E.")
    parser.add_argument("--dataset", required=False, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out", default="reports/benchmarks")
    parser.add_argument("--baseline", default=None)
    parser.add_argument("--update-baseline", action="store_true")
    parser.add_argument("--baseline-reason", default=None)
    parser.add_argument("--ci", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser


def _selected_strategies(args: argparse.Namespace) -> list[str]:
    if args.all:
        return list(STRATEGY_IDS)
    strategies: list[str] = list(args.strategy or [])
    if not strategies:
        raise ArgumentError("at least one --strategy or --all is required")
    return strategies


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    try:
        try:
            args = parser.parse_args(argv)
        except SystemExit as error:
            # argparse already printed usage/help; keep its exit code (2 bad args, 0 --help).
            return int(error.code or 0)
        strategy_ids = _selected_strategies(args)
        if args.dataset is None:
            raise ArgumentError("--dataset is required")
        if args.update_baseline and args.baseline is None:
            raise ArgumentError("--update-baseline requires --baseline")
        if args.update_baseline and not (
            args.baseline_reason and args.baseline_reason.strip()
        ):
            raise ArgumentError("--update-baseline requires a non-empty --baseline-reason")
        if args.limit is not None and args.limit <= 0:
            raise ArgumentError("--limit must be positive")

        dataset = load_dataset(args.dataset, EVALS_ROOT)
        records = dataset.records[: args.limit] if args.limit is not None else dataset.records
        identity = DatasetIdentity(
            datasetId=dataset.identity.datasetId,
            version=dataset.identity.version,
            split=dataset.identity.split,
            sha256=dataset.identity.sha256,
            records=len(records),
            sha256Full=dataset.identity.sha256 if args.limit is not None else None,
            sha256Evaluated=(
                evaluated_records_sha256(records) if args.limit is not None else None
            ),
            limit=args.limit,
        )
        provider = default_provider()
        runs = [run_strategy(strategy_id, records, provider) for strategy_id in strategy_ids]
        metadata = build_metadata(identity, tuple(strategy_ids))
        report = build_report(metadata, runs)

        if args.baseline is not None:
            baseline_path = Path(args.baseline)
            if args.update_baseline:
                baseline_payload = build_baseline(
                    report, args.baseline_reason or "unspecified"
                )
                write_baseline(baseline_path, baseline_payload)
                report["baselineUpdated"] = {
                    "path": str(baseline_path),
                    "reason": baseline_payload["reason"],
                }
            if baseline_path.is_file():
                comparison = compare_to_baseline(report, load_baseline(baseline_path))
                report["baseline"] = {"path": str(baseline_path), **comparison}
            elif not args.update_baseline:
                raise ArgumentError("baseline file not found")

        failed = [entry["id"] for entry in report["strategies"] if entry["status"] == "failed"]
        regression = report["baseline"] is not None and not report["baseline"][
            "withinTolerance"
        ]
        ok = not failed and not regression

        json_path, markdown_path = write_report(report, Path(args.out))
        summary: dict[str, Any] = {
            "ok": ok,
            "report": str(json_path),
            "markdown": str(markdown_path),
            "strategies": {
                entry["id"]: entry["status"] for entry in report["strategies"]
            },
            "failedStrategies": failed,
            "regression": regression,
        }
        if args.json:
            print(json.dumps(summary, indent=2, sort_keys=True))
        else:
            print(
                f"ok={ok} strategies={summary['strategies']} "
                f"failed={failed} regression={regression}"
            )
            print(f"report: {json_path}")
        if failed:
            return 1
        if args.ci and regression:
            return 1
        return 0
    except ArgumentError as error:
        print(error, file=sys.stderr)
        return 2
    except HarnessError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
