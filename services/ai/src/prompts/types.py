"""Immutable prompt types (T-018)."""

from collections.abc import Callable
from dataclasses import dataclass

SEMVER_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"
PROMPT_ID_PATTERN = r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$"


@dataclass(frozen=True)
class PromptEntry:
    """One versioned, immutable prompt template."""

    id: str
    version: str
    system: str
    developer: str
    user_template: str
    inputs: tuple[str, ...]


@dataclass(frozen=True)
class Message:
    """One provider-ready message with a fixed role."""

    role: str
    content: str


@dataclass(frozen=True)
class AssemblyResult:
    """All metadata a workflow needs; no secret or extra content copies."""

    prompt_id: str
    prompt_version: str
    content_hash: str
    messages: tuple[Message, ...]
    data_fields: tuple[str, ...]
    estimated_tokens: int
    limit_tokens: int
    token_breakdown: tuple[int, ...]


TokenEstimator = Callable[[str], int]


@dataclass(frozen=True)
class LockRecord:
    """One entry in the deterministic registry lock file."""

    id: str
    version: str
    sha256: str
