"""Periodic background work that runs alongside the API."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)


async def run_every(interval_seconds: float, job: Callable[[], Awaitable[None]], name: str) -> None:
    """Run ``job`` now and then once per interval, until the task is cancelled."""
    while True:
        try:
            await job()
        except Exception:
            # A database outage must not end the job for the life of the process.
            logger.exception("%s failed; retrying in %s s", name, interval_seconds)
        await asyncio.sleep(interval_seconds)
