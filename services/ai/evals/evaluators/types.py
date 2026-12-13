"""Shared metric contracts (T-013A).

Undefined metrics are represented explicitly: a :class:`MetricResult` with
``value=None`` and a non-empty ``undefinedReason`` (never a silent 0 or 1).
Input errors (for example duplicate ranked IDs) raise ``ValueError`` instead.

Details contain example IDs, numeric scores, and rule names only - never record
text.
"""

from dataclasses import dataclass, field


class UndefinedMetricError(ValueError):
    """Raised only for invalid metric inputs (not for an undefined metric)."""


@dataclass(frozen=True)
class MetricDetail:
    """One aggregate or per-example detail: IDs, a score, and an optional rule."""

    exampleId: str
    score: float
    rule: str | None = None


@dataclass(frozen=True)
class MetricResult:
    """One metric value with its sample size and optional confidence interval."""

    name: str
    value: float | None
    n: int
    ci: tuple[float, float] | None = None
    details: list[MetricDetail] = field(default_factory=list)
    undefinedReason: str | None = None

    def __post_init__(self) -> None:
        if self.n < 0:
            raise ValueError("n must not be negative")
        if self.value is None and not self.undefinedReason:
            raise ValueError("an undefined metric requires an undefinedReason")
        if self.value is not None and self.undefinedReason:
            raise ValueError("a defined metric must not have an undefinedReason")

    @property
    def defined(self) -> bool:
        return self.value is not None
