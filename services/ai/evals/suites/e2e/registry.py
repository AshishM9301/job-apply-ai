"""Tool adapter registry. The runner never constructs adapters from input."""

from collections.abc import Iterable

from suites.e2e.types import (
    DuplicateToolError,
    ToolAdapter,
    UnknownToolError,
)

_REGISTRY: dict[str, ToolAdapter] = {}


def register(adapter: ToolAdapter) -> None:
    """Register one adapter per tool; duplicates are a typed error."""
    if adapter.tool in _REGISTRY:
        raise DuplicateToolError()
    _REGISTRY[adapter.tool] = adapter


def get(tool: str) -> ToolAdapter:
    adapter = _REGISTRY.get(tool)
    if adapter is None:
        raise UnknownToolError()
    return adapter


def registered() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


def replace_for_tests(adapters: Iterable[ToolAdapter]) -> None:
    """Test-only reset; production callers use ``register`` exactly once."""
    _REGISTRY.clear()
    for adapter in adapters:
        register(adapter)


def snapshot() -> dict[str, ToolAdapter]:
    """Test-only copy of the current registry."""
    return dict(_REGISTRY)


def restore(adapters: dict[str, ToolAdapter]) -> None:
    """Test-only restoration of a registry snapshot."""
    _REGISTRY.clear()
    _REGISTRY.update(adapters)
