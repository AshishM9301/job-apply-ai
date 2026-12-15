"""Deterministic fake adapters that prove the harness, not model quality."""

import asyncio
import hashlib
from typing import Any, Literal

from suites.e2e.schema import RawScenario
from suites.e2e.types import EvidenceRef, ToolRun, Usage

FAKE_LATENCY_MS = 1.0
FAKE_USAGE = Usage(
    input_tokens=10,
    output_tokens=5,
    reasoning_tokens=None,
    model_calls=1,
    retries=0,
)
FAIL_CODE = "E_FAKE_ADAPTER"


def _evidence_id(source_type: str, locator: str) -> str:
    digest = hashlib.sha256(f"{source_type}:{locator}".encode()).hexdigest()[:16]
    return f"ev_{digest}"


def _output(scenario: RawScenario) -> dict[str, Any]:
    evidence = [
        EvidenceRef(
            id=_evidence_id(item.sourceType, item.locator),
            sourceType=item.sourceType,
            locator=item.locator,
        )
        for item in scenario.expected.requiredEvidence
    ]
    claims = [
        {
            "id": f"claim_{index}",
            "text": "SYNTHETIC_CLAIM_TEXT",
            "status": "supported" if evidence else "unsupported",
            "evidenceIds": [item.id for item in evidence],
        }
        for index in range(len(scenario.expected.requiredFields))
    ]
    output: dict[str, Any] = {key: value for key, value in scenario.expected.requiredFields.items()}
    output["claims"] = claims
    return output


class FakeToolAdapter:
    """Scripted adapter: output is derived only from expected fields."""

    mode: Literal["mock", "real"] = "mock"

    def __init__(self, tool: str) -> None:
        self.tool = tool

    async def run(self, scenario: RawScenario) -> ToolRun:
        await asyncio.sleep(0)
        evidence = [
            EvidenceRef(
                id=_evidence_id(item.sourceType, item.locator),
                sourceType=item.sourceType,
                locator=item.locator,
            )
            for item in scenario.expected.requiredEvidence
        ]
        return ToolRun(
            output=_output(scenario),
            evidence=evidence,
            usage=FAKE_USAGE,
            latency_ms=FAKE_LATENCY_MS,
            model=None,
            mode=self.mode,
            failures=[],
        )


class RaisingAdapter(FakeToolAdapter):
    async def run(self, scenario: RawScenario) -> ToolRun:
        raise RuntimeError("SENTINEL_ADAPTER_TEXT_DO_NOT_PROPAGATE")


class TimeoutAdapter(FakeToolAdapter):
    async def run(self, scenario: RawScenario) -> ToolRun:
        await asyncio.sleep(5)
        return await super().run(scenario)


class MalformedAdapter(FakeToolAdapter):
    async def run(self, scenario: RawScenario) -> ToolRun:
        run = await super().run(scenario)
        return ToolRun(
            output={"unexpected": "SYNTHETIC_WRONG_FIELD"},
            evidence=run.evidence,
            usage=run.usage,
            latency_ms=run.latency_ms,
            model=None,
            mode=self.mode,
            failures=[],
        )
