"""Structured output validation, bounded repair, budget, and deadline (T-016)."""

import asyncio
import json
from enum import StrEnum

import pytest
from pydantic import Field

from models.errors import ProviderTimeoutError
from models.types import ChatMessage, ChatRequest, ChatResponse, Usage
from schemas.base import ContractModel
from schemas.validation import ValidationOutcome
from validators import (
    MAX_INPUT_BYTES,
    BudgetExceededError,
    BudgetSettings,
    DeadlineExceededError,
    RepairExhaustedError,
    StructuredOutputRunner,
    build_repair_messages,
    validate_output,
)
from validators.repair import (
    MAX_INVALID_OUTPUT_CHARS,
    REPAIR_PROMPT_VERSION,
    REPAIR_SYSTEM_INSTRUCTION,
    TRUNCATION_MARKER,
)

OUTPUT_SENTINEL = "CANARY_MODEL_OUTPUT_SENTINEL"


class State(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class Profile(ContractModel):
    """Small canonical contract for validation tests."""

    name: str
    state: State
    skills: list[str] = Field(default_factory=list)


VALID = '{"name": "Fixture Person", "state": "active", "skills": ["python"]}'


class ScriptedProvider:
    """Deterministic fake provider: one scripted item per call."""

    name = "scripted"

    def __init__(self, script: list[str | Exception], on_call: object = None) -> None:
        self._script = script
        self._on_call = on_call
        self.requests: list[ChatRequest] = []

    async def chat(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        if callable(self._on_call):
            self._on_call()
        item = self._script[len(self.requests) - 1]
        if isinstance(item, Exception):
            raise item
        return ChatResponse(
            text=item,
            usage=Usage(input_tokens=10, output_tokens=5, total_tokens=15),
            model="scripted",
            provider="mock",
            finish_reason="stop",
            latency_ms=0.0,
        )

    async def aclose(self) -> None:
        return None


def _messages() -> list[ChatMessage]:
    return [ChatMessage(role="user", content="Extract the profile from the document.")]


def _run(provider: ScriptedProvider, **overrides: object) -> object:
    settings = overrides.pop("settings", BudgetSettings())
    runner = StructuredOutputRunner(provider, settings)  # type: ignore[arg-type]
    options = {
        "max_output_tokens": 100,
        "timeout_ms": 5000,
        "max_total_tokens": 10_000,
        **overrides,
    }
    return asyncio.run(runner.run(_messages(), Profile, **options))  # type: ignore[arg-type]


def test_valid_first_response_needs_one_call() -> None:
    provider = ScriptedProvider([VALID])
    result = _run(provider)
    assert result.calls == 1  # type: ignore[attr-defined]
    assert result.repaired is False  # type: ignore[attr-defined]
    assert result.value.name == "Fixture Person"  # type: ignore[attr-defined]
    assert result.repair_prompt_version is None  # type: ignore[attr-defined]


def test_invalid_then_valid_repairs_once() -> None:
    provider = ScriptedProvider(['{"state": "active"}', VALID])
    result = _run(provider)
    assert result.calls == 2  # type: ignore[attr-defined]
    assert result.repaired is True  # type: ignore[attr-defined]
    assert result.validation_paths == ["name"]  # type: ignore[attr-defined]
    assert result.repair_prompt_version == REPAIR_PROMPT_VERSION  # type: ignore[attr-defined]


def test_invalid_twice_raises_without_a_third_call() -> None:
    provider = ScriptedProvider(['{"state": "active"}', "still not valid"])
    with pytest.raises(RepairExhaustedError) as excinfo:
        _run(provider)
    assert len(provider.requests) == 2
    assert excinfo.value.paths == []


@pytest.mark.parametrize(
    ("text", "code", "path", "error_type"),
    [
        ("not json", "invalid_json", None, None),
        ('{"state": "active"}', "schema", "name", "missing"),
        (
            '{"name": "x", "state": "active", "extra": 1}',
            "schema",
            "extra",
            "extra_forbidden",
        ),
        ('{"name": 5, "state": "active"}', "schema", "name", "string_type"),
        ('{"name": "x", "state": "bogus"}', "schema", "state", "enum"),
    ],
)
def test_failure_classes(
    text: str, code: str, path: str | None, error_type: str | None
) -> None:
    outcome: ValidationOutcome = validate_output(text, Profile)
    assert outcome.valid is False
    assert outcome.code == code
    if path is not None:
        assert path in outcome.paths
    if error_type is not None:
        assert error_type in outcome.error_types


def test_budget_blocks_the_repair_call() -> None:
    provider = ScriptedProvider(['{"state": "active"}', VALID])
    with pytest.raises(BudgetExceededError):
        _run(provider, max_total_tokens=110)
    assert len(provider.requests) == 1


def test_deadline_blocks_the_repair_call() -> None:
    now = [0.0]

    def advance() -> None:
        now[0] += 2.0

    provider = ScriptedProvider(['{"state": "active"}', VALID], on_call=advance)
    settings = BudgetSettings(deadline_ms=1000, clock=lambda: now[0])
    with pytest.raises(DeadlineExceededError):
        _run(provider, settings=settings)
    assert len(provider.requests) == 1


def test_provider_error_is_typed_and_not_retried() -> None:
    provider = ScriptedProvider([ProviderTimeoutError("scripted", "req_structured_1")])
    with pytest.raises(ProviderTimeoutError):
        _run(provider)
    assert len(provider.requests) == 1


def test_repair_messages_are_delimited_and_do_not_mutate_originals() -> None:
    original = _messages()
    snapshot = [message.model_dump() for message in original]
    repair = build_repair_messages(original, '{"state": "active"}', Profile, ["name"])

    assert [message.model_dump() for message in original] == snapshot
    assert repair[0].role == "system"
    assert repair[0].content == REPAIR_SYSTEM_INSTRUCTION
    assert REPAIR_PROMPT_VERSION in repair[0].content
    assert repair[1] == original[0]
    added = repair[-1]
    assert added.role == "user"
    assert "<<<SCHEMA" in added.content
    assert '"properties"' in added.content
    assert "<<<DOCUMENT" in added.content
    assert "- name" in added.content
    # Only delimited data and paths, no new user content or evidence.
    assert added.content.startswith("SCHEMA (DATA")
    assert "Extract the profile" not in added.content


def test_large_invalid_output_is_truncated_and_marked() -> None:
    huge = "x" * (MAX_INVALID_OUTPUT_CHARS + 5000)
    repair = build_repair_messages(_messages(), huge, Profile, ["name"])
    content = repair[-1].content
    assert TRUNCATION_MARKER.strip() in content
    document_block = content.split("<<<DOCUMENT\n", 1)[1].split("\nDOCUMENT>>>", 1)[0]
    assert len(document_block) <= MAX_INVALID_OUTPUT_CHARS + len(TRUNCATION_MARKER)


def test_sentinel_never_appears_in_errors_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    provider = ScriptedProvider([f'{{"name": "{OUTPUT_SENTINEL}"', "also not valid"])
    with pytest.raises(RepairExhaustedError) as excinfo:
        _run(provider)
    assert OUTPUT_SENTINEL not in str(excinfo.value)
    assert OUTPUT_SENTINEL not in caplog.text


def test_oversized_input_is_rejected() -> None:
    outcome = validate_output("x" * (MAX_INPUT_BYTES + 1), Profile)
    assert outcome.valid is False
    assert outcome.code == "too_large"
    assert outcome.paths == []


def test_repair_schema_is_valid_json_in_request() -> None:
    provider = ScriptedProvider(['{"state": "active"}', VALID])
    _run(provider)
    first_schema = provider.requests[0].response_schema
    assert first_schema is not None
    assert json.loads(json.dumps(first_schema))["properties"].keys() == {
        "name",
        "state",
        "skills",
    }
