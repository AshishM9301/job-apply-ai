"""Runner with per-scenario deadlines and contained failures (T-013C)."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

from suites.e2e.registry import get, registered
from suites.e2e.schema import RawScenario
from suites.e2e.types import ToolRun

FAIL_DEADLINE = "E_DEADLINE"
FAIL_ADAPTER = "E_ADAPTER_ERROR"


@dataclass(frozen=True)
class ScenarioCase:
    """One result: IDs, status, counts, codes only; no payload text."""

    scenarioId: str
    status: str
    tool: str
    run: ToolRun | None
    failures: tuple[str, ...]


async def _execute(scenario: RawScenario) -> ScenarioCase:
    try:
        # A registry change after validation fails only this scenario.
        adapter = get(scenario.tool.value)
        run = await asyncio.wait_for(
            adapter.run(scenario), timeout=scenario.limits.deadlineMs / 1000
        )
    except TimeoutError:
        return ScenarioCase(scenario.id, "failed", scenario.tool.value, None, (FAIL_DEADLINE,))
    except Exception:
        # Never propagate exception text, prompts, or model output.
        return ScenarioCase(scenario.id, "failed", scenario.tool.value, None, (FAIL_ADAPTER,))
    if run.failures:
        codes = tuple(code for code in run.failures if code.startswith("E_"))
        return ScenarioCase(
            scenario.id, "failed", scenario.tool.value, run, codes or (FAIL_ADAPTER,)
        )
    return ScenarioCase(scenario.id, "passed", scenario.tool.value, run, ())


def run_scenarios(scenarios: Sequence[RawScenario]) -> list[ScenarioCase]:
    """Run every scenario; one failure never aborts the remaining cases."""
    return [asyncio.run(_execute(scenario)) for scenario in scenarios]


__all__ = ["FAIL_ADAPTER", "FAIL_DEADLINE", "ScenarioCase", "get", "registered", "run_scenarios"]
