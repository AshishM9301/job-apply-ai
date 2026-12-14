"""No-op cleanup hooks; T-012 owns real observability (T-011)."""

from typing import Protocol


class CleanupMetrics(Protocol):
    """Instrumentation seam with typed, value-free calls."""

    def cleanupRun(self, durationMs: int, keysDeleted: int) -> None: ...

    def cleanupFailure(self, reasonCode: str) -> None: ...


class NoopCleanupMetrics:
    """Default implementation: no counters, exporters, payloads, or logs."""

    def cleanupRun(self, durationMs: int, keysDeleted: int) -> None:
        return None

    def cleanupFailure(self, reasonCode: str) -> None:
        return None
