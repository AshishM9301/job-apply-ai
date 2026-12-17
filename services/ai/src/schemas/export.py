"""Deterministic JSON Schema export: ``python -m schemas.export``.

Prints one JSON document to stdout and nothing else. The bundle is the
canonical input of the contract generation pipeline (``scripts/generate-contracts.ps1``).
Keys are sorted, so identical sources always produce identical bytes.
"""

import json
import sys

from pydantic import BaseModel

from schemas.errors import ErrorResponse
from schemas.evidence import ClaimLedger
from schemas.job_description import JobDescription
from schemas.jobs import (
    JobCancelRequest,
    JobCreated,
    JobLookupRequest,
    JobPurgeRequest,
    JobPurgeResponse,
    JobResult,
    JobStatus,
    JobSubmitRequest,
)
from schemas.resume import ResumeProfile

# Every top-level response envelope. The rule (Manager, 2026-12-13) is that
# these carry ``schemaVersion``; nested components such as ``ErrorBody`` do not.
TOP_LEVEL_CONTRACTS: tuple[type[BaseModel], ...] = (
    ErrorResponse,
    JobCreated,
    JobStatus,
    JobSubmitRequest,
    JobLookupRequest,
    JobCancelRequest,
    JobPurgeRequest,
    JobPurgeResponse,
    JobResult,
    ClaimLedger,
    ResumeProfile,
    JobDescription,
)

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"


def build_bundle() -> dict[str, object]:
    """Merge each model's JSON Schema into one ``$defs`` bundle."""
    definitions: dict[str, object] = {}
    for model in TOP_LEVEL_CONTRACTS:
        schema = model.model_json_schema(
            by_alias=True,
            ref_template="#/$defs/{model}",
        )
        nested = schema.pop("$defs", {})
        schema.pop("$schema", None)
        candidates = {model.__name__: schema, **nested}
        for name, definition in candidates.items():
            existing = definitions.get(name)
            if existing is not None and existing != definition:
                raise ValueError(f"conflicting schema definitions for {name}")
            definitions[name] = definition
    return {"$schema": SCHEMA_DIALECT, "$defs": dict(sorted(definitions.items()))}


def main() -> int:
    try:
        bundle = build_bundle()
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"contract export failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    json.dump(bundle, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
