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


@pytest.fixture
def demo(app: FastAPI, client: AsyncClient) -> AsyncClient:
    app.state.has_demo = True
    return client


async def _pay(client: AsyncClient, problem: str, amount: int = 25_000) -> Json:
    body = {"amount": amount, "bank": "HBL", "problem": problem}
    response = await client.post("/demo/payments", json=body)
    assert response.status_code == 201, response.text
    result: Json = response.json()
    return result


async def test_demo_is_off_unless_switched_on(client: AsyncClient) -> None:
    assert (await client.get("/demo")).json() == {"is_enabled": False}

    body = {"amount": 25_000, "bank": "HBL", "problem": "stuck"}
    assert (await client.post("/demo/payments", json=body)).status_code == 404


@pytest.mark.parametrize("problem", ["stuck", "reversed", "credited_late", "no_fault"])
async def test_crow_finds_the_chosen_problem_by_itself(
    demo: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession], problem: str
) -> None:
    payment = await _pay(demo, problem)

    response = await demo.post(
        "/demo/complaints", json={"payment_id": payment["payment_id"], "text": "Paise kahan hain?"}
    )
    case = response.json()
    assert response.status_code == 201, response.text
    assert case["payment_id"] == payment["payment_id"]

    graph = build_graph(sessionmaker, ReplyWriter(), MockDelivery(), InMemorySaver())
    await advance_cases(sessionmaker, graph)

    [draft] = (await demo.get(f"/cases/{case['id']}/drafts")).json()
    assert draft["diagnosis"]["labels"] == [problem]
    assert draft["tier"] == 1


async def test_double_charge_is_linked_to_the_second_debit(
    demo: AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    payment = await _pay(demo, "duplicate")
    body = {"payment_id": payment["payment_id"], "text": "Charged twice"}
    case = (await demo.post("/demo/complaints", json=body)).json()

    graph = build_graph(sessionmaker, ReplyWriter(), MockDelivery(), InMemorySaver())
    await advance_cases(sessionmaker, graph)

    assert case["payment_id"] == payment["payment_id"]
    summary = (await demo.get(f"/cases/{case['id']}/summary")).json()
    assert summary["status"] == "manual_handling"


async def test_complaint_needs_a_payment(demo: AsyncClient) -> None:
    body = {"payment_id": "00000000-0000-0000-0000-000000000000", "text": "Hello"}

    assert (await demo.post("/demo/complaints", json=body)).status_code == 404
