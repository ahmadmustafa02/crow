import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.drafting import ReplyWriter
from app.agents.graph import build_graph
from app.agents.runner import advance_cases
from app.approvals.delivery import MockDelivery

pytestmark = pytest.mark.integration

type Json = dict[str, object]

PAYMENT = {"amount": 25_000, "bank": "HBL", "problem": "stuck"}


@pytest.fixture
def demo(app: FastAPI, client: AsyncClient) -> AsyncClient:
    app.state.has_demo = True
    return client


@pytest.fixture
async def phone(demo: AsyncClient) -> str:
    response = await demo.post("/demo/phones")
    assert response.status_code == 201, response.text
    return f"/demo/phones/{response.json()['code']}"


async def _complain(client: AsyncClient, phone: str, problem: str) -> Json:
    """Pay and complain on the phone, and return what the officer's screen then shows."""
    paid = await client.post(f"{phone}/payments", json=PAYMENT | {"problem": problem})
    assert paid.status_code == 201, paid.text
    sent = await client.post(f"{phone}/complaints", json={"text": "Paise kahan hain?"})
    assert sent.status_code == 201, sent.text
    result: Json = (await client.get(phone)).json()
    return result


async def test_demo_is_off_unless_switched_on(client: AsyncClient) -> None:
    assert (await client.get("/demo")).json() == {"is_enabled": False}
    assert (await client.post("/demo/phones")).status_code == 404


@pytest.mark.parametrize("problem", ["stuck", "reversed", "credited_late", "no_fault"])
async def test_crow_finds_the_chosen_problem_by_itself(
    demo: AsyncClient, phone: str, sessionmaker: async_sessionmaker[AsyncSession], problem: str
) -> None:
    case_id = (await _complain(demo, phone, problem))["case_id"]

    graph = build_graph(sessionmaker, ReplyWriter(), MockDelivery(), InMemorySaver())
    await advance_cases(sessionmaker, graph)

    [draft] = (await demo.get(f"/cases/{case_id}/drafts")).json()
    assert draft["diagnosis"]["labels"] == [problem]
    assert draft["tier"] == 1


async def test_double_charge_is_linked_to_the_second_debit(
    demo: AsyncClient, phone: str, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    seen = await _complain(demo, phone, "duplicate")

    graph = build_graph(sessionmaker, ReplyWriter(), MockDelivery(), InMemorySaver())
    await advance_cases(sessionmaker, graph)

    case = (await demo.get(f"/cases/{seen['case_id']}")).json()
    assert case["payment_id"] == seen["payment"]["payment_id"]  # type: ignore[index]
    summary = (await demo.get(f"/cases/{seen['case_id']}/summary")).json()
    assert summary["status"] == "manual_handling"


async def test_customer_uses_the_phone_without_signing_in(
    demo: AsyncClient,
    visitor: AsyncClient,
    phone: str,
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    assert (await demo.get(phone)).json()["is_open"] is False
    chat = (await visitor.get(f"{phone}/chat")).json()
    assert chat == {"payment": None, "text": None, "reply": None}
    assert (await demo.get(phone)).json()["is_open"] is True

    assert (await visitor.post(f"{phone}/payments", json=PAYMENT)).status_code == 201
    sent = await visitor.post(f"{phone}/complaints", json={"text": "Paise kahan hain?"})
    assert sent.status_code == 201, sent.text

    seen = (await demo.get(phone)).json()
    assert (seen["problem"], seen["text"]) == ("stuck", "Paise kahan hain?")

    graph = build_graph(sessionmaker, ReplyWriter(), MockDelivery(), InMemorySaver())
    await advance_cases(sessionmaker, graph)
    [draft] = (await demo.get(f"/cases/{seen['case_id']}/drafts")).json()
    # Nothing reaches the customer before a person has approved it.
    assert (await visitor.get(f"{phone}/chat")).json()["reply"] is None

    approval = {"content_hash": draft["content_hash"]}
    approved = await demo.post(f"/drafts/{draft['id']}/approve", json=approval)
    assert approved.status_code == 200, approved.text
    await advance_cases(sessionmaker, graph)
    assert (await visitor.get(f"{phone}/chat")).json()["reply"] == draft["content"]


async def test_phone_gets_one_payment_and_one_complaint_a_round(
    demo: AsyncClient, visitor: AsyncClient, phone: str
) -> None:
    message = {"text": "Please check"}
    assert (await visitor.post(f"{phone}/complaints", json=message)).status_code == 409
    for expected in (201, 409):
        response = await visitor.post(f"{phone}/payments", json=PAYMENT)
        assert response.status_code == expected
    for expected in (201, 409):
        response = await visitor.post(f"{phone}/complaints", json=message)
        assert response.status_code == expected

    again = (await demo.post(f"{phone}/rounds")).json()
    assert (again["payment"], again["case_id"]) == (None, None)
    assert (await visitor.post(f"{phone}/payments", json=PAYMENT)).status_code == 201


async def test_unknown_code_opens_nothing(demo: AsyncClient, visitor: AsyncClient) -> None:
    assert (await visitor.get("/demo/phones/guessed/chat")).status_code == 404
    response = await visitor.post("/demo/phones/guessed/payments", json=PAYMENT)
    assert response.status_code == 404


async def test_phone_cannot_be_used_when_the_demo_is_off(
    app: FastAPI, demo: AsyncClient, visitor: AsyncClient, phone: str
) -> None:
    app.state.has_demo = False

    assert (await visitor.get(f"{phone}/chat")).status_code == 404
    assert (await demo.post("/demo/phones")).status_code == 404
