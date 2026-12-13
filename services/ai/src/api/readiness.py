"""Extensible readiness check registry."""

import inspect
from collections.abc import Awaitable, Callable

ReadinessCheck = Callable[[], bool | Awaitable[bool]]


class ReadinessRegistry:
    """Runs named readiness checks; the default registry is empty.

    T-003 has no external dependency, so an empty registry is ready. Later
    tasks register checks (for example Redis) without changing the route.
    """

    def __init__(self) -> None:
        self._checks: list[tuple[str, ReadinessCheck]] = []

    def register(self, name: str, check: ReadinessCheck) -> None:
        """Register a named check returning True when the dependency is usable."""
        self._checks.append((name, check))

    async def run(self) -> bool:
        """Return True only when every registered check passes."""
        for _name, check in self._checks:
            try:
                outcome = check()
                if inspect.isawaitable(outcome):
                    outcome = await outcome
            except Exception:
                return False
            if not outcome:
                return False
        return True
