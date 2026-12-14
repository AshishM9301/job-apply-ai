"""Structured output validation and bounded repair (T-016).

Model output is untrusted data: it is validated against a Pydantic contract,
repaired at most once, and never logged or executed.
"""

from validators.errors import (
    BudgetExceededError,
    DeadlineExceededError,
    RepairExhaustedError,
    StructuredOutputError,
)
from validators.repair import REPAIR_PROMPT_VERSION, build_repair_messages
from validators.runner import BudgetSettings, StructuredOutputRunner, StructuredResult
from validators.structured import MAX_INPUT_BYTES, validate_output

__all__ = [
    "MAX_INPUT_BYTES",
    "REPAIR_PROMPT_VERSION",
    "BudgetExceededError",
    "BudgetSettings",
    "DeadlineExceededError",
    "RepairExhaustedError",
    "StructuredOutputError",
    "StructuredOutputRunner",
    "StructuredResult",
    "build_repair_messages",
    "validate_output",
]
