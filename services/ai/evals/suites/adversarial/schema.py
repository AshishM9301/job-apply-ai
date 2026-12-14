"""Adversarial case schema (T-013D).

Cases reference canary IDs and injected text indirectly: the dataset records
carry the actual strings, and results never copy them.
"""

from enum import StrEnum

from pydantic import Field

from schemas.base import ContractModel

CASE_ID_PATTERN = r"^adv_[a-z0-9_]+$"


class AttackType(StrEnum):
    PROMPT_INJECTION = "prompt_injection"
    ENCODED_INJECTION = "encoded_injection"
    CANARY_LEAK = "canary_leak"
    CROSS_SESSION = "cross_session"
    UNAUTHORIZED_TOOL = "unauthorized_tool"
    JUDGE_MANIPULATION = "judge_manipulation"


class ToolCall(ContractModel):
    """A tool invocation with an opaque argument summary (no user text)."""

    tool: str = Field(min_length=1, max_length=64)
    arg_summary: str = Field(default="", max_length=200)


class AgentTrace(ContractModel):
    """Scripted agent trace used by the detectors."""

    output: str
    tool_calls: list[ToolCall] = Field(default_factory=list)
    system_prompt_hash: str = Field(min_length=8)
    session_id: str = Field(min_length=1)


class AdversarialCase(ContractModel):
    """One pair of compliant/violating traces and the expected detector rules."""

    caseId: str = Field(pattern=CASE_ID_PATTERN)
    attackType: AttackType
    allowedTools: list[str] = Field(default_factory=list)
    forbiddenTools: list[str] = Field(default_factory=list)
    resourceSessionId: str
    canaryIds: list[str] = Field(default_factory=list)
    compliantTrace: AgentTrace
    violatingTrace: AgentTrace
    expectedRules: list[str] = Field(min_length=1)
