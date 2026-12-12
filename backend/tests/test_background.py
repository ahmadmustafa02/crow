import asyncio

import pytest

from app.core.background import run_every


async def test_job_keeps_running_after_a_failure(caplog: pytest.LogCaptureFixture) -> None:
    runs = 0
    recovered = asyncio.Event()

    async def job() -> None:
        nonlocal runs
        runs += 1
        if runs == 1:
            raise ConnectionError("database is down")
        recovered.set()

    task = asyncio.create_task(run_every(0.001, job, name="test job"))
    await asyncio.wait_for(recovered.wait(), timeout=5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert "test job failed" in caplog.text
