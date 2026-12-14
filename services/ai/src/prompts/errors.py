"""Typed prompt errors. Messages carry counts or names only, never content."""

from dataclasses import dataclass


class PromptError(Exception):
    """Base class for value-free prompt failures."""


class PromptNotFoundError(PromptError):
    """An unknown prompt ID was requested."""


class PromptVersionNotFoundError(PromptError):
    """A known prompt ID has no such version."""


class PromptIntegrityError(PromptError):
    """Registry/lock mismatch, forbidden template content, or failed invariant."""


class PromptAssemblyError(PromptError):
    """Invalid assembly input or a violated structural invariant."""


class PromptVersionNotRenderableError(PromptError):
    """A released prompt version cannot be rendered by the current assembler.

    Carries the prompt ID and version only; never template content.
    """

    def __init__(self, prompt_id: str, version: str) -> None:
        self.prompt_id = prompt_id
        self.version = version
        super().__init__(
            f"Prompt version is not renderable (id={prompt_id}, version={version})."
        )


@dataclass(frozen=True)
class PromptBudgetExceeded(PromptError):
    """Over-limit assembly; carries counts only, never prompt text."""

    estimated: int
    limit: int

    def __str__(self) -> str:
        return (
            "Prompt exceeds the input token budget "
            f"(estimated={self.estimated}, limit={self.limit})."
        )
