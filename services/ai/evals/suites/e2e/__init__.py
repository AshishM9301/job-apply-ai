"""End-to-end AI evaluation suite (T-013C)."""

from suites.e2e.fake_tool import FakeToolAdapter
from suites.e2e.registry import register
from suites.e2e.schema import ToolName

# Mock adapters are registered at import so raw scenarios can validate their
# tool field. T-030+ replace these with real adapters through ``register``.
for _tool in ToolName:
    register(FakeToolAdapter(_tool.value))

__all__ = ["FakeToolAdapter", "ToolName"]
