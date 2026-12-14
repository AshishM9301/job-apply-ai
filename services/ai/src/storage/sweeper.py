"""Bounded, idempotent orphan sweeper skeleton (T-011/T-011A)."""

import json
from dataclasses import dataclass
from functools import partial

from storage import keys
from storage.errors import InvalidKeyError, StorageUnavailableError, guarded
from storage.store import EphemeralStore
from storage.ttl import (
    INPUT_SWEEP_GRACE_SECONDS,
    RESULT_HARD_CAP_SECONDS,
    SWEEP_MAX_ITERATIONS,
    SWEEP_MAX_KEYS,
)


@dataclass(frozen=True)
class SweepBudget:
    max_keys: int = SWEEP_MAX_KEYS
    max_iterations: int = SWEEP_MAX_ITERATIONS


@dataclass(frozen=True)
class SweepResult:
    inputs_deleted: int
    empty_indexes_deleted: int
    keys_scanned: int
    scan_calls: int
    complete: bool


def _terminal_at(metadata: str | None) -> int | None:
    """Read `terminalAt` from job metadata; malformed values are not terminal."""
    if metadata is None:
        return None
    try:
        payload = json.loads(metadata)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    value = payload.get("terminalAt")
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


async def sweep(
    store: EphemeralStore,
    *,
    budget: SweepBudget | None = None,
) -> SweepResult:
    """Delete orphaned raw inputs and empty session indexes inside owned namespaces.

    Grace rule: an input whose job metadata is absent is only deleted when its
    remaining TTL is at most ``INPUT_SWEEP_GRACE_SECONDS`` (the queue/lease
    window). A present-but-not-terminal job is never deleted. A terminal job
    past its retention is deleted regardless of remaining TTL. An unreadable
    TTL fails safe: the input is preserved.

    Both SCANs are bounded. Completeness comes from the explicit ``exhausted``
    flags, never from match counts or inferred scan calls.
    """
    limits = budget or SweepBudget()
    now = store.now()
    inputs_deleted = 0
    empty_indexes_deleted = 0

    input_scan = await guarded(
        lambda: store.scan(
            "job:input:*",
            count=100,
            max_iterations=limits.max_iterations,
            max_keys=limits.max_keys,
        )
    )
    for input_key in input_scan.keys:
        try:
            job_id = keys.job_id_from_input_key(input_key)
        except InvalidKeyError:
            continue
        metadata = await guarded(partial(store.get, keys.job_key(job_id)))
        terminal_at = _terminal_at(metadata)
        if metadata is None:
            # No metadata yet: protect a concurrent worker's fresh input.
            try:
                remaining = await guarded(partial(store.ttl, input_key))
            except StorageUnavailableError:
                remaining = None
            should_delete = remaining is not None and remaining <= INPUT_SWEEP_GRACE_SECONDS
        elif terminal_at is not None and now >= terminal_at + RESULT_HARD_CAP_SECONDS:
            should_delete = True
        else:
            should_delete = False
        if should_delete and await guarded(partial(store.delete, input_key)):
            inputs_deleted += 1

    index_scan = await guarded(
        lambda: store.scan(
            "session_jobs:*",
            count=100,
            max_iterations=limits.max_iterations,
            max_keys=limits.max_keys,
        )
    )
    for key in index_scan.keys:
        empty = not await guarded(partial(store.smembers, key))
        if empty and await guarded(partial(store.delete, key)):
            empty_indexes_deleted += 1

    return SweepResult(
        inputs_deleted=inputs_deleted,
        empty_indexes_deleted=empty_indexes_deleted,
        keys_scanned=len(input_scan.keys) + len(index_scan.keys),
        scan_calls=input_scan.iterations + index_scan.iterations,
        complete=not input_scan.exhausted and not index_scan.exhausted,
    )
