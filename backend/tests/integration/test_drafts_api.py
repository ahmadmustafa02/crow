"""Functional Test 2 of the design specification, over HTTP."""

from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.graph import CaseGraph, build_graph
from app.agents.llm import Model
from app.agents.mock_provider import MockProvider
from app.agents.runner import advance_cases
from app.approvals.delivery import MockDelivery
from app.domain.enums import EventType, Role
from app.schemas import ComplaintIn, EventIn
from tests.factories import complaint_in, event_in
from tests.factories import user as make_user
from tests.integration.conftest import SignInAs

pytestmark = pytest.mark.integration

type Sessions = async_sessionmaker[AsyncSession]
type Json = dict[str, Any]


class Desk:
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

    async def open_case(self, amount: int = 45_000) -> None:
        paid = Decimal(amount)
        for minutes, event_type in enumerate(
            (EventType.DEBITED, EventType.FORWARDED, EventType.TIMED_OUT)
        ):
            await self._post("/events", event_in(event_type, minutes, amount=paid))
        case = (await self._post("/complaints", complaint_in(amount=paid)))["case"]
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


@pytest.fixture
async def desk(visitor: AsyncClient, sessionmaker: Sessions, sign_in_as: SignInAs) -> Desk:
    await sign_in_as(visitor, make_user(Role.OFFICER))
    return Desk(visitor, sessionmaker)


async def test_approved_case_is_resolved(desk: Desk) -> None:
    await desk.open_case()
    assert await desk.status() == "awaiting_approval"
    draft = await desk.draft()
    assert draft["tier"] == 1
    assert draft["decisions"] == []

    code, approved = await desk.decide("approve", draft)

    assert code == 200
    assert approved["status"] == "approved"
    decisions = (await desk.draft())["decisions"]
    assert isinstance(decisions, list)
    assert [item["approver_name"] for item in decisions] == ["Hira Javed"]
    await desk.run()
    assert await desk.status() == "resolved"


async def test_stale_content_hash_is_a_conflict(desk: Desk) -> None:
    await desk.open_case()

    code, _ = await desk.decide("approve", await desk.draft(), content_hash="0" * 64)

    assert code == 409
    assert await desk.status() == "awaiting_approval"


async def test_second_decision_is_a_conflict(desk: Desk) -> None:
    await desk.open_case()
    draft = await desk.draft()
    await desk.decide("approve", draft)

    assert (await desk.decide("approve", draft))[0] == 409


@pytest.mark.parametrize(
    "fields", [{}, {"reason": ""}, {"reason": "other"}, {"reason": "other", "comment": " bad "}]
)
async def test_rejection_without_a_reason_is_refused(desk: Desk, fields: Json) -> None:
    await desk.open_case()

    code, _ = await desk.decide("reject", await desk.draft(), **fields)

    assert code == 422
    assert await desk.status() == "awaiting_approval"


async def test_rejected_case_gets_a_new_draft(desk: Desk) -> None:
    await desk.open_case()
    rejected = await desk.draft()

    code, _ = await desk.decide("reject", rejected, reason="inappropriate_tone")

    assert code == 200
    assert await desk.status() == "investigating"
    await desk.run()
    assert await desk.status() == "awaiting_approval"
    assert len((await desk.client.get(f"/cases/{desk.case_id}/drafts")).json()) == 2


async def test_large_payment_needs_a_different_senior_approver(
    desk: Desk, sign_in_as: SignInAs
) -> None:
    await desk.open_case(amount=128_500)
    draft = await desk.draft()
    assert draft["tier_triggers"] == ["high_value"]

    assert (await desk.decide("approve", draft))[1]["status"] == "awaiting_senior_approval"
    await desk.run()
    assert await desk.status() == "awaiting_senior_approval"
    assert (await desk.decide("approve", draft))[0] == 403

    await sign_in_as(desk.client, make_user(Role.SENIOR_APPROVER, name="Imran Qureshi"))
    assert (await desk.decide("approve", draft))[1]["status"] == "approved"
    await desk.run()
    assert await desk.status() == "resolved"


async def test_compliance_manager_reads_but_does_not_decide(
    desk: Desk, sign_in_as: SignInAs
) -> None:
    await desk.open_case()
    await sign_in_as(desk.client, make_user(Role.COMPLIANCE_MANAGER))

    assert (await desk.decide("approve", await desk.draft()))[0] == 403


async def test_unknown_case_and_draft(desk: Desk) -> None:
    assert (await desk.client.get(f"/cases/{uuid4()}/drafts")).status_code == 404
    unknown = {"id": str(uuid4()), "content_hash": "0" * 64}
    assert (await desk.decide("approve", unknown))[0] == 404
