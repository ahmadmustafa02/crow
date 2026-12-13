"""Driving one case through the API, as the console would."""

from decimal import Decimal
from typing import Any

from httpx import AsyncClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.graph import CaseGraph, build_graph
from app.agents.llm import Model
from app.agents.mock_provider import MockProvider
from app.agents.runner import advance_cases
from app.approvals.delivery import MockDelivery
from app.domain.enums import EventType
from app.schemas import ComplaintIn, EventIn
from tests.factories import complaint_in, event_in

type Sessions = async_sessionmaker[AsyncSession]
type Json = dict[str, Any]


class ApiDesk:
    def __init__(self, visitor: AsyncClient, sessionmaker: Sessions) -> None:
        self.client = visitor
        self._sessionmaker = sessionmaker
        self._graph: CaseGraph = build_graph(
            sessionmaker, Model(MockProvider()), MockDelivery(), InMemorySaver()
        )
        self.case_id = ""

    async def _post(self, path: str, body: EventIn | ComplaintIn) -> Json:
        response = await self.client.post(path, json=body.model_dump(mode="json"))
        assert response.status_code == 201, response.text
        result: Json = response.json()
        return result

    async def open_case(self, amount: int = 45_000, **complaint: Any) -> None:
        paid = Decimal(amount)
        for minutes, event_type in enumerate(
            (EventType.DEBITED, EventType.FORWARDED, EventType.TIMED_OUT)
        ):
            await self._post("/events", event_in(event_type, minutes, amount=paid))
        case = (await self._post("/complaints", complaint_in(**({"amount": paid} | complaint))))[
            "case"
        ]
        assert isinstance(case, dict)
        self.case_id = case["id"]
        await self.run()

    async def run(self) -> None:
        await advance_cases(self._sessionmaker, self._graph)

    async def status(self) -> object:
        return (await self.client.get(f"/cases/{self.case_id}")).json()["status"]

    async def draft(self) -> dict[str, object]:
        response = await self.client.get(f"/cases/{self.case_id}/drafts")
        assert response.status_code == 200, response.text
        newest: dict[str, object] = response.json()[0]
        return newest

    async def decide(self, decision: str, draft: Json, **fields: object) -> tuple[int, Json]:
        body = {"content_hash": draft["content_hash"]} | fields
        response = await self.client.post(f"/drafts/{draft['id']}/{decision}", json=body)
        return response.status_code, response.json()
