import asyncio
import os
import sys
from collections.abc import AsyncIterator, Callable

import pytest
from redis.asyncio import Redis

from app.agents import control
from app.core.config import Environment, Settings


def pytest_asyncio_loop_factories(
    config: pytest.Config, item: pytest.Item
) -> dict[str, Callable[[], asyncio.AbstractEventLoop]]:
    # psycopg's async mode cannot run on Windows' default Proactor event loop.
    if sys.platform == "win32":
        return {"selector": asyncio.SelectorEventLoop}
    return {"default": asyncio.new_event_loop}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment=Environment.TEST,
        database_url="postgresql+psycopg://crow:crow@localhost:5432/crow_test",
    )


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    """A disposable Redis database holding the agents' switch, emptied after the test.

    Set ``CROW_TEST_REDIS_URL``, for example ``redis://localhost:6379/15``.
    """
    url = os.environ.get("CROW_TEST_REDIS_URL")
    if not url:
        pytest.skip("CROW_TEST_REDIS_URL is not set")
    client = Redis.from_url(url, decode_responses=True)
    await client.flushdb()
    control.use(client)
    yield client
    control.use(None)
    await client.flushdb()
    await client.aclose()
