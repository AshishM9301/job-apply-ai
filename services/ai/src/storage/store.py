"""Ephemeral store interface with in-memory and lazy Redis implementations."""

from __future__ import annotations

import builtins
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Any, Protocol, cast

from redis.asyncio import Redis

from storage.errors import StorageUnavailableError
from storage.ttl import require_positive_ttl


@dataclass(frozen=True)
class ScanResult:
    """Observable SCAN outcome: keys, truncation flag, and iteration count."""

    keys: list[str]
    exhausted: bool
    iterations: int


class EphemeralStore(Protocol):
    """Small async key/value + set interface; every write requires a TTL."""

    def now(self) -> int: ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...

    async def get(self, key: str) -> str | None: ...

    async def delete(self, key: str) -> bool: ...

    async def exists(self, key: str) -> bool: ...

    async def ttl(self, key: str) -> int | None: ...

    async def expire(self, key: str, ttl_seconds: int) -> bool: ...

    async def sadd(self, key: str, member: str, ttl_seconds: int) -> None: ...

    async def smembers(self, key: str) -> builtins.set[str]: ...

    async def srem(self, key: str, member: str) -> bool: ...

    async def scan(
        self, pattern: str, *, count: int, max_iterations: int, max_keys: int
    ) -> ScanResult: ...


@dataclass
class _Entry:
    value: str | builtins.set[str]
    expiry: int


class MemoryStore:
    """Deterministic offline store with an injectable clock."""

    def __init__(self, now: Callable[[], float] | None = None) -> None:
        self._now = now or time.time
        self._entries: dict[str, _Entry] = {}
        self.scan_calls = 0

    def now(self) -> int:
        return int(self._now())

    def _purge_expired(self) -> None:
        now = self.now()
        for key, entry in list(self._entries.items()):
            if entry.expiry <= now:
                del self._entries[key]

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        ttl = require_positive_ttl(ttl_seconds)
        self._purge_expired()
        self._entries[key] = _Entry(value, self.now() + ttl)

    async def get(self, key: str) -> str | None:
        self._purge_expired()
        entry = self._entries.get(key)
        if entry is None or not isinstance(entry.value, str):
            return None
        return entry.value

    async def delete(self, key: str) -> bool:
        self._purge_expired()
        return self._entries.pop(key, None) is not None

    async def exists(self, key: str) -> bool:
        self._purge_expired()
        return key in self._entries

    async def ttl(self, key: str) -> int | None:
        self._purge_expired()
        entry = self._entries.get(key)
        if entry is None:
            return None
        return max(0, entry.expiry - self.now())

    async def expire(self, key: str, ttl_seconds: int) -> bool:
        ttl = require_positive_ttl(ttl_seconds)
        self._purge_expired()
        entry = self._entries.get(key)
        if entry is None:
            return False
        entry.expiry = self.now() + ttl
        return True

    async def sadd(self, key: str, member: str, ttl_seconds: int) -> None:
        ttl = require_positive_ttl(ttl_seconds)
        self._purge_expired()
        entry = self._entries.get(key)
        if entry is None or not isinstance(entry.value, builtins.set):
            entry = _Entry(builtins.set(), self.now() + ttl)
            self._entries[key] = entry
        members = entry.value
        assert isinstance(members, builtins.set)
        members.add(member)
        entry.expiry = self.now() + ttl

    async def smembers(self, key: str) -> builtins.set[str]:
        self._purge_expired()
        entry = self._entries.get(key)
        if entry is None or not isinstance(entry.value, builtins.set):
            return builtins.set()
        return builtins.set(entry.value)

    async def srem(self, key: str, member: str) -> bool:
        self._purge_expired()
        entry = self._entries.get(key)
        if entry is None or not isinstance(entry.value, builtins.set):
            return False
        members = entry.value
        assert isinstance(members, builtins.set)
        removed = member in members
        members.discard(member)
        return removed

    async def scan(
        self, pattern: str, *, count: int, max_iterations: int, max_keys: int
    ) -> ScanResult:
        self._purge_expired()
        ordered = sorted(self._entries)
        matches: list[str] = []
        cursor = 0
        iterations = 0
        exhausted = False
        while iterations < max_iterations:
            chunk = ordered[cursor : cursor + count]
            iterations += 1
            self.scan_calls += 1
            cursor += len(chunk)
            matches.extend(key for key in chunk if fnmatchcase(key, pattern))
            if len(matches) >= max_keys:
                exhausted = True
                break
            if cursor >= len(ordered):
                break
        else:
            # The loop ended because the iteration budget ran out, not because
            # the key space was drained.
            exhausted = cursor < len(ordered)
        return ScanResult(keys=matches[:max_keys], exhausted=exhausted, iterations=iterations)


class RedisStore:
    """Production store; the client is created on first use, never at import."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._client: Redis | None = None

    def _redis(self) -> Redis:
        if self._client is None:
            self._client = Redis.from_url(self._url)
        return self._client

    def now(self) -> int:
        return int(time.time())

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        # Validate before any driver call: invalid TTL is a caller error.
        ttl = require_positive_ttl(ttl_seconds)
        try:
            await self._redis().set(key, value, ex=ttl)
        except Exception:
            raise StorageUnavailableError() from None

    async def get(self, key: str) -> str | None:
        try:
            value = await self._redis().get(key)
        except Exception:
            raise StorageUnavailableError() from None
        return value.decode() if isinstance(value, bytes) else None

    async def delete(self, key: str) -> bool:
        try:
            return bool(await self._redis().delete(key))
        except Exception:
            raise StorageUnavailableError() from None

    async def exists(self, key: str) -> bool:
        try:
            return bool(await self._redis().exists(key))
        except Exception:
            raise StorageUnavailableError() from None

    async def ttl(self, key: str) -> int | None:
        try:
            value = await cast(Awaitable[int], self._redis().ttl(key))
        except Exception:
            raise StorageUnavailableError() from None
        return value if value is not None and value >= 0 else None

    async def expire(self, key: str, ttl_seconds: int) -> bool:
        ttl = require_positive_ttl(ttl_seconds)
        try:
            return bool(await self._redis().expire(key, ttl))
        except Exception:
            raise StorageUnavailableError() from None

    async def sadd(self, key: str, member: str, ttl_seconds: int) -> None:
        ttl = require_positive_ttl(ttl_seconds)
        try:
            client = self._redis()
            async with client.pipeline(transaction=True) as pipe:
                await cast(Awaitable[Any], pipe.sadd(key, member))
                await cast(Awaitable[Any], pipe.expire(key, ttl))
                await cast(Awaitable[Any], pipe.execute())
        except Exception:
            raise StorageUnavailableError() from None

    async def smembers(self, key: str) -> builtins.set[str]:
        try:
            members = await cast(Awaitable[builtins.set[Any]], self._redis().smembers(key))
        except Exception:
            raise StorageUnavailableError() from None
        return {member.decode() if isinstance(member, bytes) else str(member) for member in members}

    async def srem(self, key: str, member: str) -> bool:
        try:
            return bool(await cast(Awaitable[int], self._redis().srem(key, member)))
        except Exception:
            raise StorageUnavailableError() from None

    async def scan(
        self, pattern: str, *, count: int, max_iterations: int, max_keys: int
    ) -> ScanResult:
        cursor: Any = 0
        matches: list[str] = []
        iterations = 0
        exhausted = False
        try:
            while iterations < max_iterations:
                cursor, found = await self._redis().scan(cursor, match=pattern, count=count)
                iterations += 1
                matches.extend(
                    key.decode() if isinstance(key, bytes) else str(key) for key in found
                )
                if len(matches) >= max_keys:
                    exhausted = True
                    break
                if cursor == 0:
                    break
            else:
                # A non-zero cursor means the key space was not fully traversed.
                exhausted = cursor != 0
        except Exception:
            raise StorageUnavailableError() from None
        return ScanResult(keys=matches[:max_keys], exhausted=exhausted, iterations=iterations)
