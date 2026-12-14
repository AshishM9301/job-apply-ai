"""Both-sides contract fixtures validated with the canonical Pydantic models.

The same JSON files are validated by the TypeScript suite in
``packages/contracts/tests/contracts.test.ts``. Fixture names must stay
identical on both sides.
"""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from schemas.errors import ErrorResponse
from schemas.evidence import Claim, ClaimLedger, EvidenceItem
from schemas.export import TOP_LEVEL_CONTRACTS
from schemas.job_description import JobDescription
from schemas.jobs import JobCreated, JobStatus
from schemas.resume import ResumeProfile

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "contracts"

MODELS: dict[str, type[BaseModel]] = {
    "ErrorResponse": ErrorResponse,
    "JobCreated": JobCreated,
    "JobStatus": JobStatus,
    "EvidenceItem": EvidenceItem,
    "Claim": Claim,
    "ClaimLedger": ClaimLedger,
    "ResumeProfile": ResumeProfile,
    "JobDescription": JobDescription,
}


def _fixtures(kind: str) -> list[tuple[str, type[BaseModel], dict[str, object]]]:
    directory = FIXTURES_DIR / kind
    fixtures = []
    for path in sorted(directory.glob("*.json")):
        model = MODELS[path.name.split(".")[0]]
        payload = json.loads(path.read_text(encoding="utf-8"))
        fixtures.append((path.name, model, payload))
    return fixtures


@pytest.mark.parametrize(
    ("name", "model", "payload"),
    _fixtures("valid"),
    ids=[name for name, _, _ in _fixtures("valid")],
)
def test_valid_fixtures_parse(
    name: str, model: type[BaseModel], payload: dict[str, object]
) -> None:
    assert model.model_validate(payload)


@pytest.mark.parametrize(
    ("name", "model", "payload"),
    _fixtures("invalid"),
    ids=[name for name, _, _ in _fixtures("invalid")],
)
def test_invalid_fixtures_are_rejected(
    name: str, model: type[BaseModel], payload: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(payload)


@pytest.mark.parametrize(
    "model", TOP_LEVEL_CONTRACTS, ids=[model.__name__ for model in TOP_LEVEL_CONTRACTS]
)
def test_top_level_contracts_declare_schema_version(model: type[BaseModel]) -> None:
    schema = model.model_json_schema(by_alias=True, ref_template="#/$defs/{model}")
    assert "schemaVersion" in schema["properties"]


def test_error_response_fixture_defaults_schema_version() -> None:
    payload = json.loads(
        (FIXTURES_DIR / "valid" / "ErrorResponse.json").read_text(encoding="utf-8")
    )
    assert "schemaVersion" not in payload
    parsed = ErrorResponse.model_validate(payload)
    assert parsed.schema_version == "1.0.0"
    assert parsed.model_dump()["schemaVersion"] == "1.0.0"


def test_job_status_wire_names_are_camel_case() -> None:
    aliases = {field.alias for field in JobStatus.model_fields.values()}
    assert {"schemaVersion", "jobId", "createdAt", "updatedAt", "expiresAt"} <= aliases
