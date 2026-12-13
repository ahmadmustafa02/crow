"""Retrying failed calls to a source (BR-44)."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

logger = logging.getLogger(__name__)

BACKOFF_SECONDS = (2, 4, 8, 16, 32)

Sleep = Callable[[float], Awaitable[None]]


async def get_with_retry(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, str],
    sleep: Sleep = asyncio.sleep,
) -> httpx.Response:
    """GET ``url``, retrying timeouts, connection failures, 429 and 5xx responses.

    Other 4xx responses are raised at once: repeating a rejected request cannot help.
    The last error is raised when every retry has failed.
    """
    for backoff in BACKOFF_SECONDS:
        try:
            return await _get(client, url, params)
        except httpx.HTTPStatusError as error:
            if not _is_temporary(error.response):
                raise
            requested = _retry_after(error.response)
            delay = backoff if requested is None else requested
            reason = f"HTTP {error.response.status_code}"
        except httpx.TransportError as error:
            delay = backoff
            reason = type(error).__name__
        logger.warning("%s: %s; retrying in %s s", url, reason, delay)
        await sleep(delay)
    return await _get(client, url, params)


async def _get(client: httpx.AsyncClient, url: str, params: dict[str, str]) -> httpx.Response:
    response = await client.get(url, params=params)
    return response.raise_for_status()


def _is_temporary(response: httpx.Response) -> bool:
    return response.status_code == httpx.codes.TOO_MANY_REQUESTS or response.is_server_error


def _retry_after(response: httpx.Response) -> float | None:
    """Read ``Retry-After``, which is either a number of seconds or an HTTP date."""
    value = response.headers.get("Retry-After", "").strip()
    if value.isascii() and value.isdigit():
        return float(value)
    try:
        until = parsedate_to_datetime(value)
    except ValueError:
        return None
    if until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    return max(0.0, (until - datetime.now(UTC)).total_seconds())
