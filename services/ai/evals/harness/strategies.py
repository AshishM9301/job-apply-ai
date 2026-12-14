"""A/B/C strategy implementations and D/E placeholders (T-015).

Mock provider only. Every output is synthetic; nothing here is model quality.

Strategies:
- A ``single_prompt``: one mock call, no schema, no retrieval.
- B ``structured_prompt``: one mock call with a response schema derived from
  the record's expected keys.
- C ``structured_retrieval``: deterministic top-k evidence selection (stable
  ranking from the T-013A retrieval helper), then one structured mock call.
- D/E: explicit ``NOT RUN`` placeholders until T-026/T-035 exist.
"""

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from evaluators.extraction import normalize_value
from evaluators.retrieval import rank_ids

from harness.errors import ArgumentError
from models.errors import ProviderError
from models.types import ChatMessage, ChatProvider, ChatRequest, ChatResponse, Usage

StrategyId = Literal["A", "B", "C", "D", "E"]

MAX_OUTPUT_TOKENS = 512
TIMEOUT_MS = 5000
RETRIEVAL_TOP_K = 3

NOT_RUN_REASONS: dict[str, str] = {
    "D": "T-026 runtime wrapper not implemented",
    "E": "T-026/T-035 not implemented",
}


@dataclass(frozen=True)
class DatasetRecord:
    """One evaluation record; text stays in memory and never enters a report."""

    recordId: str
    task: str
    split: str
    input: dict[str, Any]
    expected: dict[str, Any]


@dataclass
class StrategyResult:
    """Per-record strategy outcome. ``output`` is never written to a report."""

    recordId: str
    strategyId: str
    status: Literal["ok", "not_run", "failed"]
    output: str | None = None
    usage: Usage | None = None
    calls: int = 0
    retries: int = 0
    latencyMs: float = 0.0
    selectedEvidenceIds: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    errorCode: str | None = None


class Strategy(Protocol):
    """Provider-agnostic strategy interface."""

    id: StrategyId

    def run(self, record: DatasetRecord, provider: ChatProvider) -> StrategyResult: ...


def _invoke(provider: ChatProvider, request: ChatRequest) -> ChatResponse:
    """Run the async provider call from synchronous harness code."""
    return asyncio.run(provider.chat(request))


def build_prompt(record: DatasetRecord, extra: str = "") -> str:
    text = record.input.get("text")
    if not isinstance(text, str):
        text = json.dumps(
            {key: value for key, value in record.input.items() if key != "evidence"},
            sort_keys=True,
        )
    sections = [
        f"Synthetic task: {record.task} for {record.recordId}",
        "Input:",
        text,
    ]
    if extra:
        sections.extend(["Selected evidence:", extra])
    sections.append("Respond with a JSON object.")
    return "\n".join(sections)


def expected_schema(record: DatasetRecord) -> dict[str, Any]:
    properties: dict[str, dict[str, object]] = {key: {} for key in sorted(record.expected)}
    return {"type": "object", "properties": properties}


def _request(
    record: DatasetRecord, schema: dict[str, Any] | None, extra: str = ""
) -> ChatRequest:
    request_id = f"req_{record.recordId}"[:64]
    return ChatRequest(
        messages=[ChatMessage(role="user", content=build_prompt(record, extra))],
        response_schema=schema,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        timeout_ms=TIMEOUT_MS,
        request_id=request_id,
    )


def _execute(
    strategy_id: str,
    record: DatasetRecord,
    provider: ChatProvider,
    schema: dict[str, Any] | None,
    extra: str = "",
) -> StrategyResult:
    started = time.perf_counter()
    try:
        response = _invoke(provider, _request(record, schema, extra))
    except ProviderError as error:
        return StrategyResult(
            recordId=record.recordId,
            strategyId=strategy_id,
            status="failed",
            latencyMs=(time.perf_counter() - started) * 1000,
            notes=[error.code],
            errorCode=error.code,
        )
    return StrategyResult(
        recordId=record.recordId,
        strategyId=strategy_id,
        status="ok",
        output=response.text,
        usage=response.usage,
        calls=1,
        retries=response.retries,
        latencyMs=(time.perf_counter() - started) * 1000,
    )


def select_evidence(
    record: DatasetRecord, k: int = RETRIEVAL_TOP_K
) -> tuple[list[tuple[str, str]], list[str]]:
    """Deterministic lexical top-k selection; returns (selected, full ranking)."""
    evidence = record.input.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        return ([], [])
    items = [
        (str(item["id"]), str(item.get("text", "")))
        for item in evidence
        if isinstance(item, dict) and "id" in item
    ]
    if not items:
        return ([], [])
    query = record.input.get("query")
    if not isinstance(query, str):
        text = record.input.get("text")
        query = text if isinstance(text, str) else ""
    query_tokens = set(normalize_value(query).split())
    scores = [
        float(len(query_tokens & set(normalize_value(item_text).split())))
        for _item_id, item_text in items
    ]
    ranked = rank_ids([item_id for item_id, _ in items], scores)
    by_id = {item_id: item_text for item_id, item_text in items}
    selected = [(item_id, by_id[item_id]) for item_id in ranked[:k]]
    return (selected, ranked)


class SinglePromptStrategy:
    id: StrategyId = "A"

    def run(self, record: DatasetRecord, provider: ChatProvider) -> StrategyResult:
        return _execute("A", record, provider, None)


class StructuredPromptStrategy:
    id: StrategyId = "B"

    def run(self, record: DatasetRecord, provider: ChatProvider) -> StrategyResult:
        return _execute("B", record, provider, expected_schema(record))


class StructuredRetrievalStrategy:
    id: StrategyId = "C"

    def run(self, record: DatasetRecord, provider: ChatProvider) -> StrategyResult:
        selected, ranked = select_evidence(record)
        extra = "\n".join(f"- {item_id}: {item_text}" for item_id, item_text in selected)
        result = _execute("C", record, provider, expected_schema(record), extra)
        result.selectedEvidenceIds = [item_id for item_id, _ in selected]
        result.notes.extend([f"ranked={len(ranked)}", f"selected={len(selected)}"])
        return result


class PlaceholderStrategy:
    """Honest NOT RUN placeholder for a strategy that does not exist yet."""

    def __init__(self, strategy_id: Literal["D", "E"]) -> None:
        self.id: StrategyId = strategy_id

    def run(self, record: DatasetRecord, provider: ChatProvider) -> StrategyResult:
        return StrategyResult(
            recordId=record.recordId,
            strategyId=self.id,
            status="not_run",
            notes=[NOT_RUN_REASONS[self.id]],
        )


def create_strategy(strategy_id: str) -> Strategy:
    if strategy_id == "A":
        return SinglePromptStrategy()
    if strategy_id == "B":
        return StructuredPromptStrategy()
    if strategy_id == "C":
        return StructuredRetrievalStrategy()
    if strategy_id == "D":
        return PlaceholderStrategy("D")
    if strategy_id == "E":
        return PlaceholderStrategy("E")
    raise ArgumentError(f"unknown strategy: {strategy_id}")
