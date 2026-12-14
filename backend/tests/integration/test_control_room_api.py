from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.delivery import ReplyDelivery
from app.correlation.ingest import ingest
from app.domain.enums import ComplaintChannel, Rail, Role
from app.models import AuditEntry, Incident
from app.monitoring.control_room import read_control_room
from app.monitoring.incidents import update_incidents
from app.monitoring.routes import Route
from app.simulator.traffic import Traffic
from tests.factories import user as make_user
from tests.integration.conftest import SignInAs

pytestmark = pytest.mark.integration

HBL = Route(Rail.ONELINK_IBFT, "HBL")
HBL_RAAST = Route(Rail.RAAST, "HBL")
MCB = Route(Rail.ONELINK_IBFT, "MCB")


class Outbox(ReplyDelivery):
    def __init__(self) -> None:
        self.sent: list[tuple[UUID, str, str]] = []

    async def deliver(
        self, action_id: UUID, channel: ComplaintChannel, customer_reference: str, content: str
    ) -> None:
        self.sent.append((action_id, customer_reference, content))


class Town:
    """Payments flowing through Crow, with a clock that the test moves."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.outbox = Outbox()
        self.traffic = Traffic(seed=7)
        self.now = datetime.now(UTC)
        self.traffic.start(self.now)

    async def wait(self, seconds: float) -> None:
        for _ in range(int(seconds * 2)):
            self.now += timedelta(seconds=0.5)
            await ingest(self.session, self.traffic.advance(self.now))
            self.traffic.stored()
            if self.now.microsecond < 500_000:
                await update_incidents(self.session, self.outbox, self.now)

    async def look(self) -> Any:
        return (await read_control_room(self.session, self.now)).model_dump(mode="json")

    async def incidents(self) -> list[Incident]:
        return list(await self.session.scalars(select(Incident).order_by(Incident.number)))


@pytest.fixture
def town(session: AsyncSession) -> Town:
    return Town(session)


async def test_quiet_town_has_no_incident(town: Town) -> None:
    await town.wait(60)

    seen = await town.look()
    assert seen["incident"] is None
    assert not any(route["is_silent"] for route in seen["routes"])
    assert seen["per_minute"] > 60
    assert len(seen["routes"]) == 10
    assert sum(volume["answered"] for volume in seen["volumes"]) > 60
    assert sum(volume["waiting"] for volume in seen["volumes"]) == 0


async def test_crow_notices_one_silent_route_and_names_it(town: Town) -> None:
    await town.wait(45)
    town.traffic.silence(frozenset({HBL}))
    await town.wait(45)

    seen = await town.look()
    incident = seen["incident"]
    assert (incident["banks"], incident["rails"]) == (["HBL"], ["onelink_ibft"])
    assert not incident["is_whole_bank"]
    assert [(route["bank"], route["rail"]) for route in seen["routes"] if route["is_silent"]] == [
        ("HBL", "onelink_ibft")
    ]
    assert incident["waiting"] == incident["payments"] >= 4
    assert incident["waiting_amount"] > 0
    assert incident["complaints"] == 0
    [notice] = incident["notices"]
    assert notice["approved_at"] is None
    assert notice["recipients"] == incident["waiting"]
    # Nothing goes out before a person has approved it.
    assert town.outbox.sent == []


async def test_bank_that_is_silent_on_every_rail_is_one_incident(town: Town) -> None:
    await town.wait(45)
    town.traffic.silence(frozenset({HBL, HBL_RAAST}))
    await town.wait(75)

    assert len(await town.incidents()) == 1
    assert (await town.look())["incident"]["is_whole_bank"]


async def test_round_from_silence_to_recovery(
    town: Town, client: AsyncClient, session: AsyncSession
) -> None:
    await town.wait(45)
    town.traffic.silence(frozenset({HBL}))
    await town.wait(45)
    [notice] = (await town.look())["incident"]["notices"]
    path = f"/control-room/messages/{notice['id']}/approve"

    refused = await client.post(path, json={"content_hash": "0" * 64})
    assert refused.status_code == 409
    approved = await client.post(path, json={"content_hash": notice["content_hash"]})
    assert approved.status_code == 200, approved.text
    again = await client.post(path, json={"content_hash": notice["content_hash"]})
    assert again.status_code == 409

    await town.wait(20)
    seen = (await town.look())["incident"]
    # It also went to the customers who joined after the approval, and once to each.
    assert len(town.outbox.sent) == seen["payments"] == seen["notices"][0]["recipients"]
    assert len({message_id for message_id, _, _ in town.outbox.sent}) == len(town.outbox.sent)
    assert {content for _, _, content in town.outbox.sent} == {notice["content"]}

    town.traffic.silence(frozenset())
    await town.wait(30)
    over = (await town.look())["incident"]
    assert over["recovered_at"] is not None
    assert over["answering_since"] is not None
    assert (over["arrived"], over["not_arrived"], over["waiting"]) == (over["payments"], 0, 0)
    arrival = over["notices"][1]
    assert arrival["kind"] == "arrival"
    assert arrival["recipients"] == over["payments"]

    before = len(town.outbox.sent)
    path = f"/control-room/messages/{arrival['id']}/approve"
    await client.post(path, json={"content_hash": arrival["content_hash"]})
    await town.wait(4)
    assert len(town.outbox.sent) == before + over["payments"]

    actions = list(
        await session.scalars(
            select(AuditEntry.action)
            .where(AuditEntry.action.startswith("incident."))
            .order_by(AuditEntry.seq)
        )
    )
    assert actions[:3] == [
        "incident.opened",
        "incident.message_approved",
        "incident.customers_told",
    ]
    assert "incident.recovered" in actions
    assert actions[-2:] == ["incident.message_approved", "incident.customers_told"]


async def test_nobody_hears_of_an_arrival_who_was_not_told_of_the_delay(town: Town) -> None:
    await town.wait(90)
    town.traffic.silence(frozenset({MCB}))
    await town.wait(75)
    town.traffic.silence(frozenset())
    await town.wait(30)

    incident = (await town.look())["incident"]
    assert incident["recovered_at"] is not None
    assert [notice["kind"] for notice in incident["notices"]] == ["delay"]
    assert town.outbox.sent == []


async def test_delay_cannot_be_approved_once_it_is_over(town: Town, client: AsyncClient) -> None:
    await town.wait(45)
    town.traffic.silence(frozenset({HBL}))
    await town.wait(45)
    town.traffic.silence(frozenset())
    await town.wait(30)
    [notice] = (await town.look())["incident"]["notices"]

    response = await client.post(
        f"/control-room/messages/{notice['id']}/approve",
        json={"content_hash": notice["content_hash"]},
    )

    assert response.status_code == 409


async def test_old_records_are_not_taken_for_an_outage(
    client: AsyncClient, app: FastAPI, session: AsyncSession
) -> None:
    """The phone demo makes payments that are 45 minutes old when they arrive."""
    app.state.has_demo = True
    for _ in range(6):
        code = (await client.post("/demo/phones")).json()["code"]
        paid = await client.post(
            f"/demo/phones/{code}/payments",
            json={"amount": 25_000, "bank": "HBL", "problem": "stuck"},
        )
        assert paid.status_code == 201, paid.text

    await update_incidents(session, Outbox(), datetime.now(UTC))

    assert (await client.get("/control-room")).json()["incident"] is None


async def test_traffic_is_controlled_from_the_demo(client: AsyncClient, app: FastAPI) -> None:
    assert (await client.get("/demo/traffic")).status_code == 404
    app.state.has_demo = True
    silenced = [{"rail": "raast", "bank": "HBL"}]

    changed = await client.put("/demo/traffic", json={"is_running": True, "silenced": silenced})

    assert changed.status_code == 200, changed.text
    assert changed.json()["silenced"] == silenced
    stopped = await client.put("/demo/traffic", json={"is_running": False})
    assert stopped.json() == {"is_running": False, "stops_at": None, "silenced": []}


@pytest.mark.parametrize(
    ("role", "may_look", "may_approve"),
    [
        (Role.COMPLIANCE_MANAGER, 200, 403),
        (Role.ADMINISTRATOR, 403, 403),
        (Role.SENIOR_APPROVER, 200, 404),
    ],
)
async def test_who_may_use_it(
    visitor: AsyncClient, sign_in_as: SignInAs, role: Role, may_look: int, may_approve: int
) -> None:
    assert (await visitor.get("/control-room")).status_code == 401
    await sign_in_as(visitor, make_user(role))

    assert (await visitor.get("/control-room")).status_code == may_look
    approval = await visitor.post(
        f"/control-room/messages/{UUID(int=1)}/approve", json={"content_hash": "0" * 64}
    )
    assert approval.status_code == may_approve
