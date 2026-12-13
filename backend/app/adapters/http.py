"""Fetching records from a source that serves them as a JSON array over HTTP."""

import asyncio
import json
from datetime import datetime

import httpx

from app.adapters.base import SourceAdapter
from app.adapters.retry import Sleep, get_with_retry

_JSON_WHITESPACE = " \t\n\r"


class HttpSourceAdapter(SourceAdapter):
    def __init__(self, client: httpx.AsyncClient, url: str, sleep: Sleep = asyncio.sleep) -> None:
        self._client = client
        self._url = url
        self._sleep = sleep

    async def fetch(self, since: datetime | None) -> list[str]:
        params = {} if since is None else {"since": since.isoformat()}
        response = await get_with_retry(self._client, self._url, params, self._sleep)
        # Decoded strictly: a replaced character would silently alter the evidence.
        return split_array(response.content.decode("utf-8"))


def split_array(body: str) -> list[str]:
    """Cut a JSON array into the text of its elements, unchanged.

    Parsing and re-serialising would change spacing, key order or number formatting, and
    the stored record would no longer be what the source sent (BR-17).
    """
    decoder = json.JSONDecoder()
    position = _skip_whitespace(body, 0)
    if body[position : position + 1] != "[":
        raise ValueError("source response is not a JSON array")
    position = _skip_whitespace(body, position + 1)
    records: list[str] = []
    if body[position : position + 1] == "]":
        return _finish(body, position, records)
    while True:
        _, end = decoder.raw_decode(body, position)
        records.append(body[position:end])
        position = _skip_whitespace(body, end)
        separator = body[position : position + 1]
        if separator == "]":
            return _finish(body, position, records)
        if separator != ",":
            raise ValueError("source response is not a valid JSON array")
        position = _skip_whitespace(body, position + 1)


def _finish(body: str, closing: int, records: list[str]) -> list[str]:
    if _skip_whitespace(body, closing + 1) != len(body):
        raise ValueError("source response has content after its JSON array")
    return records


def _skip_whitespace(body: str, position: int) -> int:
    while position < len(body) and body[position] in _JSON_WHITESPACE:
        position += 1
    return position
