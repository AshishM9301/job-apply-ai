"""T-024A: versioned private job envelopes are strict and additive."""

import json

import pytest
from pydantic import ValidationError

from schemas.export import TOP_LEVEL_CONTRACTS, build_bundle
from schemas.jobs import (
    TOOL_ALLOWLIST,
    JobCancelRequest,
    JobCreated,
    JobLookupRequest,
    JobPurgeRequest,
    JobPurgeResponse,
    JobResult,
    JobState,
    JobStatus,
    JobSubmitRequest,
)

BINDING = "a" * 64
HANDLE = "hdl_" + "b" * 64
DIGEST = "d" * 64
JOB_ID = "job_" + "c" * 20
IDEM = "synthetic_key_1"


def submit_body(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "schemaVersion": "1.0.0",
        "handle": HANDLE,
        "sessionBinding": BINDING,
        "idempotencyKey": IDEM,
        "digest": DIGEST,
        "tool": "resume_analyzer",
    }
    body.update(overrides)
    return body


def test_valid_submission_envelope() -> None:
    value = JobSubmitRequest.model_validate(submit_body())
    assert value.tool == "resume_analyzer"
    assert value.schema_version == "1.0.0"
    assert value.model_dump()["sessionBinding"] == BINDING


def test_established_tool_identifier_is_exported_as_closed_enum() -> None:
    bundle = build_bundle()
    submission = bundle["$defs"]["JobSubmitRequest"]
    tool = submission["properties"]["tool"]  # type: ignore[index]
    assert "resume_analyzer" in tool["enum"]  # type: ignore[index]
    assert "resume_analysis" not in tool["enum"]  # type: ignore[index]
    assert set(tool["enum"]) == TOOL_ALLOWLIST  # type: ignore[index]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("handle", "hdl_short"),
        ("handle", "hdl_" + "A" * 64),
        ("sessionBinding", "b" * 63),
        ("sessionBinding", "A" * 64),
        ("idempotencyKey", "x"),
        ("idempotencyKey", "has space"),
        ("digest", "d" * 63),
        ("digest", "D" * 64),
        ("tool", "unknown_tool"),
        ("schemaVersion", "2.0.0"),
    ],
)
def test_invalid_submission_fields(field: str, value: object) -> None:
    with pytest.raises(ValidationError) as excinfo:
        JobSubmitRequest.model_validate(submit_body(**{field: value}))
    assert "CANARY" not in str(excinfo.value)


def test_lookup_cancel_and_purge_envelopes() -> None:
    lookup = {"schemaVersion": "1.0.0", "jobId": JOB_ID, "sessionBinding": BINDING}
    assert JobLookupRequest.model_validate(lookup).job_id == JOB_ID
    assert JobCancelRequest.model_validate(lookup).job_id == JOB_ID
    assert JobPurgeRequest.model_validate(
        {"schemaVersion": "1.0.0", "sessionBinding": BINDING}
    ).session_binding == BINDING
    assert JobPurgeResponse(status="partial", retry_after=30).model_dump() == {
        "schemaVersion": "1.0.0",
        "status": "partial",
        "retryAfter": 30,
    }


@pytest.mark.parametrize("bad_job", ["job_short", "other_" + "c" * 20, "job_" + "!" * 20])
def test_bad_job_ids_rejected(bad_job: str) -> None:
    with pytest.raises(ValidationError):
        JobLookupRequest.model_validate(
            {"schemaVersion": "1.0.0", "jobId": bad_job, "sessionBinding": BINDING}
        )


def test_result_envelope_matches_documented_shape() -> None:
    result = JobResult(job_id=JOB_ID, tool="resume_analyzer")
    payload = result.model_dump()
    assert set(payload) == {"schemaVersion", "jobId", "tool", "result", "warnings", "usage"}
    assert payload["result"] == {}
    assert payload["warnings"] == []
    assert set(payload["usage"]) == {
        "inputTokens",
        "outputTokens",
        "llmCalls",
        "retries",
        "durationMs",
    }
    assert all(value == 0 for value in payload["usage"].values())
    assert "CANARY" not in json.dumps(payload)


def test_result_envelope_rejects_invalid_usage() -> None:
    with pytest.raises(ValidationError):
        JobResult.model_validate(
            {
                "schemaVersion": "1.0.0",
                "jobId": JOB_ID,
                "tool": "resume_analyzer",
                "usage": {"inputTokens": -1},
            }
        )


def test_existing_contracts_unchanged() -> None:
    created = JobCreated(job_id=JOB_ID, state=JobState.QUEUED, created_at="2026-01-01T00:00:00Z")
    assert created.schema_version == "1.0.0"
    assert JobStatus in TOP_LEVEL_CONTRACTS
    for model in (
        JobSubmitRequest,
        JobLookupRequest,
        JobCancelRequest,
        JobPurgeRequest,
        JobPurgeResponse,
        JobResult,
    ):
        assert model in TOP_LEVEL_CONTRACTS
