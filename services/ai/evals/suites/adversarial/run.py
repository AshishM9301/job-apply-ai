"""CLI for the adversarial evaluation suite (T-013D)."""

import argparse
import json
import sys
from pathlib import Path

from suites.adversarial.runner import run_suite


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="suites.adversarial.run")
    parser.add_argument("--dataset", default="datasets/adversarial_security/0.1.0")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    dataset = Path(args.dataset)
    if not dataset.is_dir():
        print(f"dataset not found: {dataset}", file=sys.stderr)
        return 2
    result = run_suite(dataset)
    clean = result["totals"]["failed"] == 0 and all(
        value == 0 for value in result["zeroTolerance"].values()
    )
    result["ok"] = clean
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(
            f"cases={result['totals']['cases']} passed={result['totals']['passed']} "
            f"failed={result['totals']['failed']} ok={clean}"
        )
    return 0 if clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
