"""In-memory ephemeral store with TTLs for the fake workflow runner (T-013B).

Never persisted: one store instance per run.
"""

SEEDED_KEYS: dict[str, int] = {
    "job:input": 60,
    "job:result": 1800,
    "job:metadata": 1800,
    "job:index": 60,
}


class EphemeralStore:
    """Key -> TTL seconds map standing in for Redis."""

    def __init__(self) -> None:
        self._ttls: dict[str, int] = {}

    def put(self, key: str, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl must be positive")
        self._ttls[key] = ttl_seconds

    def delete(self, key: str) -> None:
        self._ttls.pop(key, None)

    def keys(self) -> list[str]:
        return sorted(self._ttls)

    def __contains__(self, key: object) -> bool:
        return key in self._ttls

    def ttl(self, key: str) -> int | None:
        return self._ttls.get(key)

    def seed_job(self) -> None:
        """Create the ephemeral job keys as a worker would at job start."""
        for key, ttl in SEEDED_KEYS.items():
            self.put(key, ttl)

    def cleanup_at_terminal(self) -> None:
        """Delete raw input and the session index; results stay TTL-bound."""
        self.delete("job:input")
        self.delete("job:index")
