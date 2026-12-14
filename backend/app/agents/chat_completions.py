"""A provider for any service that speaks the OpenAI chat completions API.

OpenAI, Google Gemini, Groq, OpenRouter and a local Ollama all do, so changing vendor is a
matter of configuration.
"""

import json
from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import BaseModel, SecretStr

from app.agents.llm import Message, Model, ModelUnavailableError, ProviderError
from app.core.config import Settings

# Worth another try. Any other refusal, such as a wrong key or model name, will not go away.
_TEMPORARY = frozenset(
    {httpx.codes.REQUEST_TIMEOUT, httpx.codes.CONFLICT, httpx.codes.TOO_MANY_REQUESTS}
)


class ChatCompletionsProvider:
    def __init__(
        self, client: httpx.AsyncClient, url: str, model: str, api_key: SecretStr | None
    ) -> None:
        self._client = client
        self._url = f"{url.rstrip('/')}/chat/completions"
        self._model = model
        self._headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"} if api_key else {}

    async def complete(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
        # The schema goes into the prompt because vendors differ in which parts of JSON Schema
        # they can enforce. The gateway validates every answer, so nothing rests on this.
        form = (
            "Answer with one JSON object that matches this JSON Schema, and nothing else:\n"
            + json.dumps(schema.model_json_schema())
        )
        # In one system message: Gemini reads only one of several and drops the rest silently.
        system = [item.content for item in messages if item.role == "system"]
        conversation = [item for item in messages if item.role != "system"]
        # No temperature: reasoning models refuse the request if it is set.
        body = {
            "model": self._model,
            "messages": [
                {"role": item.role, "content": item.content}
                for item in (Message("system", "\n\n".join((*system, form))), *conversation)
            ],
            "response_format": {"type": "json_object"},
        }
        try:
            response = await self._client.post(self._url, json=body, headers=self._headers)
        except httpx.RequestError as error:
            raise ProviderError(type(error).__name__) from error
        # The body is left out of every message: it can repeat what was sent.
        if response.is_server_error or response.status_code in _TEMPORARY:
            raise ProviderError(f"HTTP {response.status_code}")
        if not response.is_success:
            raise ModelUnavailableError(
                f"the model service refused the request: HTTP {response.status_code}"
            )
        return _answer_in(response)


def _answer_in(response: httpx.Response) -> str:
    try:
        payload: Any = response.json()
        answer = payload["choices"][0]["message"]["content"]
    except (ValueError, LookupError, TypeError) as error:
        raise ProviderError("the response holds no answer") from error
    if not isinstance(answer, str):
        raise ProviderError("the response holds no answer")
    return answer


def configured_model(settings: Settings, client: httpx.AsyncClient) -> tuple[Model, str] | None:
    """Return the configured model and its name, or ``None`` if there is none."""
    if settings.llm_url is None or settings.llm_model is None:
        return None
    provider = ChatCompletionsProvider(
        client, str(settings.llm_url), settings.llm_model, settings.llm_api_key
    )
    return Model(provider), settings.llm_model
