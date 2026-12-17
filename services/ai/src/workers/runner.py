"""Single-worker runtime entrypoint (``python -m workers.runner``, T-024).

Uses the verified T-024C worker with one persistent ``RedisWorkerStore``
instance so bounded cleanup and reclaim cursors persist across processing
iterations. No HTTP port, public route, model call, or payload log is added.
"""

from __future__ import annotations

import asyncio
import signal

from config.settings import Settings, get_settings
from storage.worker import RedisWorkerStore
from workers.worker import JournalWorker, WorkerRunResult


class WorkerConfigurationError(RuntimeError):
    """Safe runtime startup error; names no values or secrets."""


def build_worker(
    settings: Settings,
    *,
    poll_wait_ms: int = 100,
) -> tuple[JournalWorker, RedisWorkerStore]:
    if settings.redis_url is None:
        raise WorkerConfigurationError("APPLYSMART_REDIS_URL is required for the worker.")
    store = RedisWorkerStore.from_url(settings.redis_url.get_secret_value())
    worker = JournalWorker.from_settings(store, settings, poll_wait_ms=poll_wait_ms)
    return worker, store


async def run_worker(
    *,
    settings: Settings | None = None,
    stop_event: asyncio.Event | None = None,
    poll_wait_ms: int = 100,
) -> WorkerRunResult:
    """Run bounded polling until the stop event is set; close the store on exit."""
    resolved = settings if settings is not None else get_settings()
    worker, store = build_worker(resolved, poll_wait_ms=poll_wait_ms)
    try:
        return await worker.run_forever(stop_event=stop_event)
    finally:
        await store.close()


async def _main(
    *,
    settings: Settings | None = None,
    register_signals: bool = True,
) -> int:
    stop = asyncio.Event()
    if register_signals:
        try:
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError, ValueError):
            pass
    await run_worker(settings=settings, stop_event=stop)
    return 0


def main(settings: Settings | None = None) -> int:
    try:
        return asyncio.run(_main(settings=settings))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
