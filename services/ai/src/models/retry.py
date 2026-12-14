"""Bounded retry policy for provider calls (T-014)."""

import asyncio
from collections.abc import Awaitable, Callable

from models.errors import ProviderError

Sleep = Callable[[float], Awaitable[None]]


async def call_with_retries[T](
    operation: Callable[[], Awaitable[T]],
    *,
    max_retries: int,
    backoff_ms: int,
    sleep: Sleep = asyncio.sleep,
) -> tuple[T, int]:
    """Run ``operation`` retrying only retryable ``ProviderError``s.

    Returns the result and the number of retries performed. Retries are
    bounded by ``max_retries`` (0..2 enforced by settings); non-retryable
    errors propagate immediately.
    """
    if max_retries < 0:
        raise ValueError("max_retries must not be negative")
    if backoff_ms <= 0:
        raise ValueError("backoff_ms must be positive")

    retries = 0
    while True:
        try:
            return await operation(), retries
        except ProviderError as error:
            if not error.retryable or retries >= max_retries:
                raise
            retries += 1
            await sleep(backoff_ms * retries / 1000)
