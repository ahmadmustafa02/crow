import json
from collections.abc import Sequence
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from app.agents.chat_completions import ChatCompletionsProvider
from app.agents.llm import Message, ModelUnavailableError, ProviderError


class Answer(BaseModel):
    value: int


def _answer(content: object) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


async def _ask(
    reply: httpx.Response | httpx.RequestError,
    api_key: SecretStr | None = None,
    messages: Sequence[Message] = (Message("user", "question"),),
) -> tuple[str, httpx.Request]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(reply, httpx.RequestError):
            raise reply
        return reply

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
        provider = ChatCompletionsProvider(client, "https://llm.test/v1/", "small", api_key)
        answer = await provider.complete(messages, Answer)
    return answer, seen[0]


async def test_request_names_the_model_and_the_expected_form() -> None:
    answer, request = await _ask(_answer('{"value": 7}'), SecretStr("secret"))

    body: dict[str, Any] = json.loads(request.content)
    assert answer == '{"value": 7}'
    assert str(request.url) == "https://llm.test/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer secret"
    assert body["model"] == "small"
    assert '"value"' in body["messages"][0]["content"]
    assert body["messages"][1] == {"role": "user", "content": "question"}


async def test_instructions_and_form_share_one_system_message() -> None:
    _, request = await _ask(
        _answer("{}"), messages=(Message("system", "Be brief."), Message("user", "question"))
    )

    system, question = json.loads(request.content)["messages"]
    assert system["role"] == "system"
    assert system["content"].startswith("Be brief.")
    assert '"value"' in system["content"]
    assert question == {"role": "user", "content": "question"}


async def test_a_local_model_needs_no_key() -> None:
    _, request = await _ask(_answer("{}"))

    assert "Authorization" not in request.headers


@pytest.mark.parametrize(
    "reply",
    [
        httpx.ReadTimeout("slow"),
        httpx.ConnectError("down"),
        httpx.DecodingError("broken gzip"),
        httpx.Response(429),
        httpx.Response(503),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json=[]),
        _answer(None),
    ],
)
async def test_failure_that_may_pass_can_be_retried(
    reply: httpx.Response | httpx.RequestError,
) -> None:
    with pytest.raises(ProviderError):
        await _ask(reply)


@pytest.mark.parametrize("status", [400, 401, 404])
async def test_refusal_is_final_and_does_not_repeat_the_response(status: int) -> None:
    with pytest.raises(ModelUnavailableError, match=str(status)) as refusal:
        await _ask(httpx.Response(status, text="what the customer wrote"))

    assert "customer" not in str(refusal.value)
