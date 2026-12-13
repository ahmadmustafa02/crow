from collections.abc import Sequence

import pytest
from pydantic import BaseModel

from app.agents.llm import Message, Model, ModelFailedError, ProviderError


class Answer(BaseModel):
    value: int


class Provider:
    """Gives each reply in turn, repeating the last, and records what it was asked."""

    def __init__(self, *replies: str | ProviderError) -> None:
        self._replies = list(replies)
        self.calls: list[list[Message]] = []
        self.waits: list[float] = []

    async def complete(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
        self.calls.append(list(messages))
        reply = self._replies.pop(0) if len(self._replies) > 1 else self._replies[0]
        if isinstance(reply, ProviderError):
            raise reply
        return reply

    async def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)

    async def ask(self, text: str = "question") -> Answer:
        return await Model(self, self.sleep).complete([Message("user", text)], Answer)


DOWN = ProviderError("down")
GOOD = '{"value": 7}'


async def test_provider_never_sees_personal_identifiers() -> None:
    provider = Provider(GOOD)

    await provider.ask("sent from 03001234417 to PK36HABB0000123456787712")

    assert provider.calls[0][0].content == "sent from [PHONE] to [IBAN]"


async def test_failed_call_is_retried() -> None:
    provider = Provider(DOWN, DOWN, GOOD)

    assert (await provider.ask()).value == 7
    assert provider.waits == [2, 4]


async def test_gives_up_after_three_call_retries() -> None:
    provider = Provider(DOWN)

    with pytest.raises(ModelFailedError):
        await provider.ask()

    assert provider.waits == [2, 4, 8]
    assert len(provider.calls) == 4


async def test_invalid_answer_is_sent_back() -> None:
    provider = Provider('{"value": "many"}', GOOD)

    assert (await provider.ask()).value == 7
    assert "value" in provider.calls[1][-1].content


async def test_gives_up_after_two_invalid_answer_retries() -> None:
    provider = Provider("not json")

    with pytest.raises(ModelFailedError):
        await provider.ask()

    assert len(provider.calls) == 3
