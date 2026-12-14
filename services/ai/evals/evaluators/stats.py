"""Statistical helpers with explicit, documented parameters (T-013A1)."""

import random
from collections.abc import Callable, Sequence
from statistics import NormalDist

DEFAULT_CONFIDENCE = 0.95
DEFAULT_BOOTSTRAP_ITERATIONS = 1000
# Fixed seed so every bootstrap interval is reproducible and reviewable.
DEFAULT_BOOTSTRAP_SEED = 20261214


def _validate_common(iterations: int, confidence: float) -> None:
    if iterations <= 0:
        raise ValueError("iterations must be positive")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be in (0, 1)")


def _percentile_interval(samples: list[float], confidence: float) -> tuple[float, float]:
    ordered = sorted(samples)
    last = len(ordered) - 1
    alpha = (1 - confidence) / 2
    lower_index = max(0, min(last, int(alpha * len(ordered))))
    upper_index = max(0, min(last, int((1 - alpha) * len(ordered))))
    return (ordered[lower_index], ordered[upper_index])


def wilson_interval(
    successes: int, n: int, confidence: float = DEFAULT_CONFIDENCE
) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion.

    Raises ``ValueError`` when ``n <= 0``, ``successes`` is outside ``[0, n]``,
    or ``confidence`` is not in ``(0, 1)``.
    """
    if n <= 0:
        raise ValueError("n must be positive")
    if successes < 0 or successes > n:
        raise ValueError("successes must satisfy 0 <= successes <= n")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be in (0, 1)")

    z = NormalDist().inv_cdf(1 - (1 - confidence) / 2)
    proportion = successes / n
    denominator = 1 + z * z / n
    center = (proportion + z * z / (2 * n)) / denominator
    margin = (
        z * ((proportion * (1 - proportion) / n + z * z / (4 * n * n)) ** 0.5) / denominator
    )
    return (max(0.0, center - margin), min(1.0, center + margin))


def bootstrap_ci(
    values: Sequence[float],
    statistic: Callable[[Sequence[float]], float],
    iterations: int = DEFAULT_BOOTSTRAP_ITERATIONS,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    confidence: float = DEFAULT_CONFIDENCE,
) -> tuple[float, float]:
    """Percentile bootstrap interval for a statistic of per-example scores.

    The same values, statistic, iterations, and seed always produce the same
    interval; a different seed may change it.
    """
    if not values:
        raise ValueError("values must not be empty")
    _validate_common(iterations, confidence)

    rng = random.Random(seed)
    count = len(values)
    samples = [
        statistic([values[rng.randrange(count)] for _ in range(count)])
        for _ in range(iterations)
    ]
    return _percentile_interval(samples, confidence)


def bootstrap_ratio_ci(
    numerators: Sequence[float],
    denominators: Sequence[float],
    iterations: int = DEFAULT_BOOTSTRAP_ITERATIONS,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    confidence: float = DEFAULT_CONFIDENCE,
) -> tuple[float, float]:
    """Percentile bootstrap for a ratio of summed per-example counts.

    Used for F1-like metrics that are not simple means: each resample sums the
    per-example numerator/denominator pairs and recomputes the ratio.
    """
    if len(numerators) != len(denominators):
        raise ValueError("numerators and denominators must have the same length")
    if not numerators:
        raise ValueError("counts must not be empty")
    _validate_common(iterations, confidence)

    rng = random.Random(seed)
    count = len(numerators)
    samples: list[float] = []
    for _ in range(iterations):
        total_numerator = 0.0
        total_denominator = 0.0
        for _ in range(count):
            index = rng.randrange(count)
            total_numerator += numerators[index]
            total_denominator += denominators[index]
        samples.append(total_numerator / total_denominator if total_denominator else 0.0)
    return _percentile_interval(samples, confidence)
