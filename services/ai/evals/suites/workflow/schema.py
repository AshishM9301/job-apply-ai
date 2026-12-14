"""Scenario schema for the workflow evaluation suite (T-013B).

Scenarios are synthetic descriptions of graph shape, per-visit node behavior,
limits, cancellation phases, and an expected trace. They never contain real
data: ``input.text`` must be a ``SYNTHETIC_`` sentinel.

Notes:
- ``nodeBehavior[node]`` is consumed per visit; when the list is exhausted the
  last entry repeats.
- A node without behavior entries follows its single outgoing edge, if any.
- Behavior ``next`` values are deliberately *not* validated against the graph
  here: an undeclared edge is a scenario failure detected by the runner, which
  is how the negative scenario ``wf_invalid_transition`` is expressed.
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCENARIO_TAGS = frozenset(
    {
        "routing",
        "retry",
        "cleanup",
        "cancel",
        "budget",
        "hitl",
        "fault",
        "negative",
        "happy_path",
    }
)

_CANCEL_PREFIXES = ("before_node:", "during_node:", "after_node:")


class WorkflowName(StrEnum):
    """Workflows a scenario may target (all fake until T-026)."""

    GAP_FINDER = "gap_finder"
    QUESTIONNAIRE = "questionnaire"
    RESUME_CREATOR = "resume_creator"
    COVER_LETTER = "cover_letter"
    RESUME_ANALYZER = "resume_analyzer"
    JD_ANALYZER = "jd_analyzer"


class InputPayload(BaseModel):
    """Synthetic scenario input; real data is rejected."""

    model_config = ConfigDict(extra="forbid")

    synthetic: Literal[True]
    text: str = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def _sentinel_only(cls, value: str) -> str:
        if not value.startswith("SYNTHETIC_"):
            raise ValueError("must be a SYNTHETIC_ sentinel, never real data")
        return value


class GraphDefinition(BaseModel):
    """Declared nodes and directed edges."""

    model_config = ConfigDict(extra="forbid")

    entry: str = Field(min_length=1)
    nodes: list[str] = Field(min_length=1)
    edges: list[tuple[str, str]]

    @model_validator(mode="after")
    def _consistent(self) -> "GraphDefinition":
        if len(set(self.nodes)) != len(self.nodes):
            raise ValueError("nodes must be unique")
        if self.entry not in self.nodes:
            raise ValueError("entry must be a declared node")
        for left, right in self.edges:
            if left not in self.nodes or right not in self.nodes:
                raise ValueError("edges must reference declared nodes")
        return self


class NodeBehavior(BaseModel):
    """What one visit of a node does."""

    model_config = ConfigDict(extra="forbid")

    next: str
    llmCalls: int = Field(default=0, ge=0)
    toolCalls: int = Field(default=0, ge=0)
    fault: Literal["timeout", "raise"] | None = None
    interrupt: bool = False
    advanceClockMs: int = Field(default=0, ge=0)


class Limits(BaseModel):
    """Execution budgets for one scenario."""

    model_config = ConfigDict(extra="forbid")

    maxSteps: int = Field(gt=0)
    maxLlmCalls: int = Field(gt=0)
    maxToolCalls: int = Field(ge=0)
    maxRetries: int = Field(ge=0, le=3)
    deadlineMs: int = Field(gt=0)


class ExpectedOutcome(BaseModel):
    """The trace the scenario expects (deliberately wrong in negative cases)."""

    model_config = ConfigDict(extra="forbid")

    terminalState: Literal["succeeded", "failed", "cancelled", "expired"]
    visited: list[str]
    transitions: list[tuple[str, str]]
    llmCalls: int = Field(ge=0)
    toolCalls: int = Field(ge=0)
    retries: int = Field(ge=0)
    failureReason: str | None = None
    storageKeysAfter: list[str]
    pauses: int = Field(default=0, ge=0)


class WorkflowScenario(BaseModel):
    """One validated workflow evaluation scenario."""

    model_config = ConfigDict(extra="forbid")

    scenarioId: str = Field(pattern=r"^[a-z0-9_]+$")
    workflow: WorkflowName
    tags: list[str] = Field(min_length=1)
    input: InputPayload
    graph: GraphDefinition
    nodeBehavior: dict[str, list[NodeBehavior]]
    limits: Limits
    cancelAt: str | None = None
    expected: ExpectedOutcome

    @field_validator("tags")
    @classmethod
    def _known_tags(cls, tags: list[str]) -> list[str]:
        unknown = sorted(set(tags) - SCENARIO_TAGS)
        if unknown:
            raise ValueError(f"unknown tags: {', '.join(unknown)}")
        return tags

    @field_validator("nodeBehavior")
    @classmethod
    def _behaviors_for_declared_nodes(
        cls, value: dict[str, list[NodeBehavior]], info: object
    ) -> dict[str, list[NodeBehavior]]:
        data = getattr(info, "data", {})
        graph = data.get("graph")
        if graph is not None:
            unknown = sorted(set(value) - set(graph.nodes))
            if unknown:
                raise ValueError(f"behaviors for undeclared nodes: {', '.join(unknown)}")
        for node, entries in value.items():
            if not entries:
                raise ValueError(f"empty behavior list for node: {node}")
        return value

    @field_validator("cancelAt")
    @classmethod
    def _valid_cancel_phase(cls, value: str | None) -> str | None:
        if value is None or value == "before_first_node":
            return value
        for prefix in _CANCEL_PREFIXES:
            if value.startswith(prefix) and value[len(prefix) :]:
                return value
        raise ValueError(
            "must be null, before_first_node, before_node:<name>, "
            "during_node:<name>, or after_node:<name>"
        )
