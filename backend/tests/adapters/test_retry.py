from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from app.adapters.retry import get_with_retry

Reply = httpx.Response | Exception


class Source:
    """Answers with each reply in turn, repeating the last, and records every wait."""

    def __init__(self, *replies: Reply) -> None:
        self._replies = list(replies)
        self.requests: list[httpx.Request] = []
        self.waits: list[float] = []

    async def _sleep(self, seconds: float) -> None:
        self.waits.append(seconds)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def get(self) -> str:
        transport = httpx.MockTransport(self._answer)
        async with httpx.AsyncClient(transport=transport) as client:
            response = await get_with_retry(client, "http://source.test", {}, self._sleep)
            return response.text


def _ok() -> httpx.Response:
    return httpx.Response(200, text="[1]")


async def test_backs_off_exponentially_and_gives_up_after_five_retries() -> None:
    source = Source(httpx.Response(503))

    with pytest.raises(httpx.HTTPStatusError):
        await source.get()

    assert source.waits == [2, 4, 8, 16, 32]
    assert len(source.requests) == 6


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("refused"),
        httpx.ReadTimeout("slow"),
        httpx.Response(429),
        httpx.Response(500),
    ],
)
async def test_temporary_failure_is_retried(failure: Reply) -> None:
    source = Source(failure, _ok())

    assert await source.get() == "[1]"
    assert source.waits == [2]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
async def test_rejected_request_is_not_retried(status: int) -> None:
    source = Source(httpx.Response(status))

    with pytest.raises(httpx.HTTPStatusError):
        await source.get()

    assert source.waits == []


async def test_retry_after_takes_precedence_for_its_own_attempt_only() -> None:
    source = Source(httpx.Response(429, headers={"Retry-After": "90"}), httpx.Response(503), _ok())

    await source.get()

    assert source.waits == [90, 4]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (lambda: format_datetime(datetime.now(UTC) + timedelta(seconds=60), usegmt=True), 60),
        (lambda: "Tue, 10 Nov 2020 09:00:00 GMT", 0),
        (lambda: "soon", 2),
    ],
)
async def test_retry_after_formats(value: Callable[[], str], expected: float) -> None:
    source = Source(httpx.Response(503, headers={"Retry-After": value()}), _ok())

    await source.get()

    assert source.waits == [pytest.approx(expected, abs=2 if expected == 60 else 0)]
