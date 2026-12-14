"""Typed harness failures (T-015).

Messages are fixed and user-safe: they never contain record text, prompts, or
model output.
"""


class HarnessError(Exception):
    """Base harness failure with a stable code."""

    code: str

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ArgumentError(HarnessError):
    """Invalid CLI arguments or configuration (exit code 2)."""

    def __init__(self, message: str) -> None:
        super().__init__("E_ARGUMENT", message)


class DatasetError(HarnessError):
    """Missing, invalid, or empty dataset (exit code 1)."""

    def __init__(self, message: str) -> None:
        super().__init__("E_DATASET", message)


class ReportError(HarnessError):
    """The report could not be built or written (exit code 1)."""

    def __init__(self, message: str) -> None:
        super().__init__("E_REPORT", message)
