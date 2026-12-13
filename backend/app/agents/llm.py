"""Calling a language model, whoever provides it."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from typing import Literal, Protocol

from pydantic import BaseModel, ValidationError

from app.agents.redaction import redact

logger = logging.getLogger(__name__)

# BR-23.
CALL_BACKOFF_SECONDS = (2, 4, 8)
MAX_SCHEMA_RETRIES = 2


@dataclass(frozen=True, slots=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


class ProviderError(Exception):
    """The provider could not answer this time: a timeout, an outage or a rate limit."""


class ModelFailedError(Exception):
    """No usable answer within the allowed attempts. A person has to take over."""


class ModelUnavailableError(ModelFailedError):
    """The model could not be reached at all, so it says nothing about the case."""


class LLMProvider(Protocol):
    """One model vendor.

    Implementations raise :class:`ProviderError` when a call fails, or
    :class:`ModelUnavailableError` when trying again cannot help.
    """

    async def complete(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
        """Return JSON text that should match ``schema``."""
        ...


class Model:
    """The only way agents reach a provider, so redaction cannot be left out (BR-50)."""

    def __init__(
        self, provider: LLMProvider, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    ) -> None:
        self._provider = provider
        self._sleep = sleep

    async def complete[T: BaseModel](self, messages: Sequence[Message], schema: type[T]) -> T:
        """Return an answer that matches ``schema``, or raise :class:`ModelFailedError`."""
        safe = [replace(message, content=redact(message.content)) for message in messages]
        for _ in range(1 + MAX_SCHEMA_RETRIES):
            answer = await self._call(safe, schema)
            try:
                return schema.model_validate_json(answer)
            except ValidationError as error:
                logger.warning("model answer does not match %s", schema.__name__)
                fields = sorted({".".join(map(str, item["loc"])) for item in error.errors()})
                safe.append(Message("user", f"Invalid JSON for the schema. Fix: {fields}"))
        raise ModelFailedError(f"no valid {schema.__name__} after {MAX_SCHEMA_RETRIES} retries")

    async def _call(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
        for delay in CALL_BACKOFF_SECONDS:
            try:
                return await self._provider.complete(messages, schema)
            except ProviderError as error:
                logger.warning("model call failed: %s; retrying in %s s", error, delay)
            await self._sleep(delay)
        try:
            return await self._provider.complete(messages, schema)
        except ProviderError as error:
            raise ModelUnavailableError("model is unavailable") from error
