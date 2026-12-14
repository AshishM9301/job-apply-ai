"""Terminal and orphan cleanup contracts (T-011)."""

from dataclasses import dataclass

from storage import keys
from storage.store import EphemeralStore
from storage.ttl import result_ttl


@dataclass(frozen=True)
class CleanupResult:
    """Counts and booleans only: no values, payloads, or bindings."""

    input_deleted: bool
    metadata_ttl_updated: bool
    result_ttl_updated: bool
    index_member_removed: bool


async def cleanupTerminalJob(
    store: EphemeralStore,
    job_id: str,
    terminal_at: int,
    *,
    result_retention: int,
    binding: str | None = None,
) -> CleanupResult:
    """Delete raw input first, then bound metadata/result TTLs to terminal time.

    Idempotent: a second call deletes nothing and reports false flags. Only the
    supplied job's keys and index membership are touched.
    """
    validated = keys.validate_job_id(job_id)
    input_deleted = await store.delete(keys.job_input_key(validated))

    ttl = result_ttl(result_retention)
    remaining = max(1, min(ttl, terminal_at + ttl - store.now()))
    metadata_updated = await store.expire(keys.job_key(validated), remaining)
    result_updated = await store.expire(keys.job_result_key(validated), remaining)

    removed = False
    if binding is not None:
        removed = await store.srem(keys.session_jobs_key(binding), validated)

    return CleanupResult(
        input_deleted=input_deleted,
        metadata_ttl_updated=metadata_updated,
        result_ttl_updated=result_updated,
        index_member_removed=removed,
    )


async def cleanupExpiredOrphan(
    store: EphemeralStore,
    job_id: str,
    *,
    binding: str | None = None,
) -> CleanupResult:
    """Clean a queued/interrupted job that never reached a terminal state.

    The raw input is always deleted. Metadata and result, if present, are left
    with the shortest positive TTL so their own expiry finishes the cleanup.
    """
    validated = keys.validate_job_id(job_id)
    input_deleted = await store.delete(keys.job_input_key(validated))
    metadata_updated = await store.expire(keys.job_key(validated), 1)
    result_updated = await store.expire(keys.job_result_key(validated), 1)

    removed = False
    if binding is not None:
        removed = await store.srem(keys.session_jobs_key(binding), validated)

    return CleanupResult(
        input_deleted=input_deleted,
        metadata_ttl_updated=metadata_updated,
        result_ttl_updated=result_updated,
        index_member_removed=removed,
    )
