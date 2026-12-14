"""Single-use nonce store with a 60-second TTL (T-009)."""

import time
from collections.abc import Callable
from typing import Protocol

from redis.asyncio import Redis

NONCE_TTL_SECONDS = 60


class NonceStoreUnavailable(Exception):
    """Nonce storage cannot be reached; callers return a retryable 503."""


class NonceStore(Protocol):
    """Claim a nonce exactly once. True means the caller may proceed."""

    async def claim(self, nonce: str) -> bool: ...


class InMemoryNonceStore:
    """Deterministic offline store; time is injectable for TTL tests."""

    def __init__(
        self,
        now: Callable[[], float] | None = None,
        ttl_seconds: int = NONCE_TTL_SECONDS,
    ) -> None:
        self._now = now or time.time
        self._ttl = ttl_seconds
        self._claims: dict[str, float] = {}

    async def claim(self, nonce: str) -> bool:
        now = self._now()
        for key, expiry in list(self._claims.items()):
            if expiry <= now:
                del self._claims[key]
        if nonce in self._claims:
            return False
        self._claims[nonce] = now + self._ttl
        return True


class RedisNonceStore:
    """Production store: SET nonce:{nonce} "1" NX EX 60."""

    def __init__(self, client: Redis) -> None:
        self._client = client

    async def claim(self, nonce: str) -> bool:
        try:
            result = await self._client.set(
                f"nonce:{nonce}", "1", nx=True, ex=NONCE_TTL_SECONDS
            )
        except Exception:
            # Never expose driver text, URLs, keys, or credentials.
            raise NonceStoreUnavailable() from None
        return bool(result)
