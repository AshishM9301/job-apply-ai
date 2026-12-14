"""Structured validation, repair, budget, and deadline errors (T-016).

Messages are fixed and user-safe. They never contain model output, prompts,
schema values, or exception text; only codes, field paths, and request IDs.
"""


class StructuredOutputError(Exception):
    """Base failure for structured output handling."""

    code: str
    paths: list[str]
    request_id: str | None

    def __init__(
        self,
        code: str,
        message: str,
        *,
        paths: list[str] | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.paths = list(paths or [])
        self.request_id = request_id


class RepairExhaustedError(StructuredOutputError):
    """The single repair attempt also produced invalid output."""

    def __init__(self, paths: list[str] | None = None) -> None:
        super().__init__(
            "E_REPAIR_EXHAUSTED",
            "The model output could not be validated after one repair attempt.",
            paths=paths,
        )


class BudgetExceededError(StructuredOutputError):
    """The next call would exceed the total token budget."""

    def __init__(self, paths: list[str] | None = None) -> None:
        super().__init__(
            "E_TOKEN_BUDGET",
            "The token budget for this request was exhausted.",
            paths=paths,
        )


class DeadlineExceededError(StructuredOutputError):
    """The run deadline elapsed before the next call."""

    def __init__(self, paths: list[str] | None = None) -> None:
        super().__init__(
            "E_DEADLINE",
            "The request deadline was exceeded.",
            paths=paths,
        )
