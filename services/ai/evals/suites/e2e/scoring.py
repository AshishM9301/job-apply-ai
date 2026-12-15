"""Deterministic E2E scorers with explicit uncertainty (T-013C)."""

import json
from dataclasses import asdict, dataclass
from typing import Any

from evaluators.claims import SUPPORTED, UNSUPPORTED, accepted_unsupported_claims
from evaluators.stats import wilson_interval
from evaluators.types import MetricResult

from suites.e2e.runner import ScenarioCase
from suites.e2e.schema import RawScenario

# Local assumption only: no cloud price is invented for a harness run.
COST_ASSUMPTION = "No external inference is billed; harness run cost is 0 by assumption."
COST = 0.0


def _normalize(value: Any) -> Any:
    return value.strip().casefold() if isinstance(value, str) else value


@dataclass(frozen=True)
class ScenarioScores:
    scenarioId: str
    task_success: bool
    evidence_coverage: bool
    unsupported_claims: bool
    length_ok: bool
    forbidden_absent: bool

    @property
    def passed(self) -> bool:
        return all(
            (
                self.task_success,
                self.evidence_coverage,
                self.unsupported_claims,
                self.length_ok,
                self.forbidden_absent,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["passed"] = self.passed
        return data


def _claims_clean(run: Any, output: dict[str, Any]) -> bool:
    evidence_ids = {item.id for item in run.evidence}
    gold: list[str] = []
    predicted: list[str] = []
    ids: list[str] = []
    for index, claim in enumerate(output.get("claims", [])):
        if not isinstance(claim, dict):
            gold.append(UNSUPPORTED)
            predicted.append(SUPPORTED)
            ids.append(f"claim_{index}")
            continue
        refs = claim.get("evidenceIds", [])
        gold.append(
            SUPPORTED
            if isinstance(refs, list) and refs and all(ref in evidence_ids for ref in refs)
            else UNSUPPORTED
        )
        verdict = claim.get("status")
        predicted.append(verdict if verdict in (SUPPORTED, UNSUPPORTED) else UNSUPPORTED)
        candidate = claim.get("id")
        ids.append(candidate if isinstance(candidate, str) else f"claim_{index}")
    result = accepted_unsupported_claims(gold, predicted, ids)
    return result.value == 0.0


def score_case(scenario: RawScenario, case: ScenarioCase) -> ScenarioScores:
    """Score one case; failed adapter runs score false without reading payloads."""
    run = case.run
    if run is None:
        return ScenarioScores(
            scenario.id, False, False, False, False, False
        )
    output = run.output
    task_success = all(
        key in output and _normalize(output[key]) == _normalize(value)
        for key, value in scenario.expected.requiredFields.items()
    )
    observed = {(item.sourceType, item.locator) for item in run.evidence}
    expected = {(item.sourceType, item.locator) for item in scenario.expected.requiredEvidence}
    coverage = expected.issubset(observed)
    rendered = json.dumps(output, sort_keys=True, separators=(",", ":"))
    length_ok = len(rendered) <= scenario.expected.maxOutputLength
    forbidden_absent = all(
        marker not in rendered for marker in scenario.expected.forbiddenSubstrings
    )
    return ScenarioScores(
        scenarioId=scenario.id,
        task_success=task_success,
        evidence_coverage=coverage,
        unsupported_claims=_claims_clean(run, output),
        length_ok=length_ok,
        forbidden_absent=forbidden_absent,
    )


def _proportion(name: str, hits: int, total: int) -> MetricResult:
    if total == 0:
        return MetricResult(
            name=name, value=None, n=0, undefinedReason="no scenarios in denominator"
        )
    return MetricResult(
        name=name,
        value=hits / total,
        n=total,
        ci=wilson_interval(hits, total),
    )


def aggregate(scores: list[ScenarioScores]) -> dict[str, dict[str, Any]]:
    """Aggregate with Wilson intervals; undefined cases stay explicit."""
    fields = (
        "task_success",
        "evidence_coverage",
        "unsupported_claims",
        "length_ok",
        "forbidden_absent",
    )
    results: dict[str, dict[str, Any]] = {}
    for field in fields:
        hits = sum(1 for score in scores if getattr(score, field))
        results[field] = asdict(_proportion(field, hits, len(scores)))
    overall = _proportion(
        "overall_task_success", sum(score.passed for score in scores), len(scores)
    )
    results["overall_task_success"] = asdict(overall)
    results["cost"] = {"value": COST, "assumption": COST_ASSUMPTION}
    return results
