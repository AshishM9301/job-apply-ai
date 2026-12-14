"""Structured-output runner with one bounded repair (T-016).

Exactly one repair attempt is allowed. Every call is preceded by deadline and
token-budget checks, and the per-call timeout is clamped to the remaining
deadline.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import BaseModel

from models.types import ChatMessage, ChatProvider, ChatRequest, Usage
from validators.errors import (
    BudgetExceededError,
    DeadlineExceededError,
    RepairExhaustedError,
)
from validators.repair import REPAIR_PROMPT_VERSION, build_repair_messages
from validators.structured import validate_output


@dataclass(frozen=True)
class BudgetSettings:
    """Whole-run budget. ``clock`` is injectable for deterministic tests."""

    deadline_ms: int = 120_000
    clock: Callable[[], float] = time.monotonic


@dataclass(frozen=True)
class StructuredResult:
    """Validated value plus call and token accounting (no raw output)."""

    value: BaseModel
    repaired: bool
    calls: int
    usage: Usage
    latency_ms: float
    validation_paths: list[str] = field(default_factory=list)
    repair_prompt_version: str | None = None


class StructuredOutputRunner:
    """Calls a provider, validates, and repairs at most once."""

    def __init__(self, provider: ChatProvider, settings: BudgetSettings) -> None:
        self._provider = provider
        self._settings = settings

    async def run(
        self,
        messages: list[ChatMessage],
        model_type: type[BaseModel],
        *,
        max_output_tokens: int,
        temperature: float = 0.0,
        timeout_ms: int,
        max_total_tokens: int,
    ) -> StructuredResult:
        started = self._settings.clock()
        used_tokens = 0
        total_input = 0
        total_output = 0
        calls = 0
        validation_paths: list[str] = []
        repair_attempted = False
        request_messages = list(messages)
        response_schema = model_type.model_json_schema()

        while True:
            elapsed_ms = (self._settings.clock() - started) * 1000
            remaining_ms = self._settings.deadline_ms - elapsed_ms
            if remaining_ms <= 0:
                raise DeadlineExceededError(paths=validation_paths)
            if used_tokens + max_output_tokens > max_total_tokens:
                raise BudgetExceededError(paths=validation_paths)
            per_call_timeout = int(min(timeout_ms, remaining_ms))
            if per_call_timeout <= 0:
                raise DeadlineExceededError(paths=validation_paths)

            calls += 1
            request = ChatRequest(
                messages=request_messages,
                response_schema=response_schema,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
                timeout_ms=per_call_timeout,
                request_id=f"req_structured_{calls}",
            )
            response = await self._provider.chat(request)
            total_input += response.usage.input_tokens
            total_output += response.usage.output_tokens
            used_tokens += response.usage.total_tokens or (
                response.usage.input_tokens + response.usage.output_tokens
            )

            outcome = validate_output(response.text, model_type)
            if outcome.valid and isinstance(outcome.value, model_type):
                return StructuredResult(
                    value=outcome.value,
                    repaired=repair_attempted,
                    calls=calls,
                    usage=Usage(
                        input_tokens=total_input,
                        output_tokens=total_output,
                        total_tokens=total_input + total_output,
                    ),
                    latency_ms=(self._settings.clock() - started) * 1000,
                    validation_paths=validation_paths,
                    repair_prompt_version=(
                        REPAIR_PROMPT_VERSION if repair_attempted else None
                    ),
                )

            validation_paths = outcome.paths
            if repair_attempted:
                raise RepairExhaustedError(paths=outcome.paths)
            repair_attempted = True
            request_messages = build_repair_messages(
                messages, response.text, model_type, outcome.paths
            )
