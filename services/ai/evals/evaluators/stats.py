"""Statistical helpers with explicit, documented parameters (T-013A)."""

from collections.abc import Callable, Sequence
from statistics import NormalDist

DEFAULT_CONFIDENCE = 0.95
DEFAULT_BOOTSTRAP_ITERATIONS = 1000
# Fixed seed so every bootstrap interval is reproducible and reviewable.
DEFAULT_BOOTSTRAP_SEED = 20261214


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
    """Percentile bootstrap interval with a fixed, recorded seed.

    The same values, statistic, iterations, and seed always produce the same
    interval; a different seed may change it.
    """
    import random

    if not values:
        raise ValueError("values must not be empty")
    if iterations <= 0:
        raise ValueError("iterations must be positive")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be in (0, 1)")

    rng = random.Random(seed)
    count = len(values)
    samples = sorted(
        statistic([values[rng.randrange(count)] for _ in range(count)])
        for _ in range(iterations)
    )
    alpha = (1 - confidence) / 2
    lower_index = max(0, min(iterations - 1, int(alpha * iterations)))
    upper_index = max(0, min(iterations - 1, int((1 - alpha) * iterations)))
    return (samples[lower_index], samples[upper_index])
