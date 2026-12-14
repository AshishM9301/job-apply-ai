"""Session-scoped purge contract (T-011)."""

from dataclasses import dataclass

from storage import keys
from storage.errors import InvalidKeyError
from storage.store import EphemeralStore
from storage.ttl import PURGE_MAX_ITERATIONS, PURGE_MAX_KEYS


@dataclass(frozen=True)
class PurgeResult:
    """A count and an honest completion flag; no key values or bindings."""

    deleted: int
    complete: bool


async def purgeSessionBinding(
    store: EphemeralStore,
    binding: str,
    *,
    max_keys: int = PURGE_MAX_KEYS,
    max_iterations: int = PURGE_MAX_ITERATIONS,
) -> PurgeResult:
    """Delete every job key owned by one binding, bounded by a SCAN budget.

    Idempotent and scoped to a validated 64-hex binding; a raw session ID is
    rejected. If the budget is exhausted the result is `complete: false` and
    TTL expiry remains the backstop.
    """
    validated = keys.validate_binding(binding)
    index_key = keys.session_jobs_key(validated)
    job_ids: set[str] = await store.smembers(index_key)

    deleted = 0
    for candidate in sorted(job_ids):
        try:
            job_id = keys.validate_job_id(candidate)
        except InvalidKeyError:
            # Corrupt index member: never interpolate it into a key.
            continue
        for key in (
            keys.job_key(job_id),
            keys.job_input_key(job_id),
            keys.job_result_key(job_id),
        ):
            if await store.delete(key):
                deleted += 1

    idem_scan = await store.scan(
        f"idem:{validated}:*",
        count=100,
        max_iterations=max_iterations,
        max_keys=max_keys,
    )
    for key in idem_scan.keys:
        if await store.delete(key):
            deleted += 1

    if await store.delete(index_key):
        deleted += 1

    # Completeness comes from the explicit SCAN flag, never from match counts.
    return PurgeResult(deleted=deleted, complete=not idem_scan.exhausted)
