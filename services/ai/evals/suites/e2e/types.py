"""Adapter contracts for the end-to-end AI evaluation suite (T-013C).

No model is called by the fake adapter. ``ToolRun`` carries only IDs, counts,
scores, and codes; it never carries raw input, prompts, or model output text.
"""

from dataclasses import dataclass
from typing import Any, Literal, Protocol


class E2EError(Exception):
    """Base typed error; messages never contain scenario or model content."""


class UnknownToolError(E2EError):
    def __init__(self) -> None:
        super().__init__("Unknown evaluation tool.")
        self.name = "UnknownToolError"


class DuplicateToolError(E2EError):
    def __init__(self) -> None:
        super().__init__("Evaluation tool is already registered.")
        self.name = "DuplicateToolError"


@dataclass(frozen=True)
class EvidenceRef:
    """A stable evidence ID and source locator; never the source text."""

    id: str
    sourceType: str
    locator: str


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int | None = None
    model_calls: int = 0
    retries: int = 0


@dataclass(frozen=True)
class ToolModel:
    """Identity of the engine used for a run; ``None`` means mock harness."""

    name: str | None = None
    version: str | None = None
    digest: str | None = None
    quantization: str | None = None


@dataclass(frozen=True)
class ToolRun:
    output: dict[str, Any]
    evidence: list[EvidenceRef]
    usage: Usage
    latency_ms: float
    model: ToolModel | None
    mode: Literal["mock", "real"]
    failures: list[str]

    def __post_init__(self) -> None:
        if self.mode not in ("mock", "real"):
            raise ValueError("invalid tool run mode")


class ToolAdapter(Protocol):
    """Implemented by T-030+ real tools and by the deterministic fake."""

    tool: str

    async def run(self, scenario: Any) -> ToolRun: ...
