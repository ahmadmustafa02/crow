from collections import Counter
from datetime import datetime, time, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.correlation.ingest import ingest
from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import Role
from app.models import AuditEntry
from app.simulator.generate import ORDINARY_MIX, Run, simulate
from tests.factories import user as make_user
from tests.integration.conftest import SignInAs

pytestmark = pytest.mark.integration

YESTERDAY = datetime.now(PAKISTAN_TIME).date() - timedelta(days=1)


@pytest.fixture
async def day(app: FastAPI, session: AsyncSession) -> Run:
    """Yesterday's payments, and the demo that makes the rails' files for them."""
    app.state.has_demo = True
    start = datetime.combine(YESTERDAY, time(), PAKISTAN_TIME)
    run = simulate(seed=20261214, payments=150, start=start, mix=ORDINARY_MIX, has_complaints=False)
    await ingest(
        session,
        [event for event in run.events() if event.occurred_at <= datetime.now(PAKISTAN_TIME)],
    )
    return run


async def get_file(client: AsyncClient, rail: str = "onelink_ibft") -> dict[str, Any]:
    response = await client.get(f"/demo/settlement-files/{rail}")
    assert response.status_code == 200, response.text
    file: dict[str, Any] = response.json()
    return file


async def check(client: AsyncClient, file: dict[str, Any]) -> dict[str, Any]:
    response = await client.post("/reconciliations", json=file)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


@pytest.mark.usefixtures("day")
@pytest.mark.parametrize("rail", ["onelink_ibft", "raast"])
async def test_finds_every_mistake_in_a_file(client: AsyncClient, rail: str) -> None:
    file = await get_file(client, rail)

    result = await check(client, file)

    kinds = Counter(one["kind"] for one in result["differences"])
    assert kinds["missing"] == 3
    assert kinds["paid_twice"] == 2
    assert kinds["wrong_amount"] == 2
    assert kinds["unknown"] == 1
    assert (result["rail"], result["day"]) == (rail, YESTERDAY.isoformat())
    assert result["agreed"] == result["payments"] - len(result["differences"])
    for one in result["differences"]:
        assert (one["reference"] in result["claim"]) == (one["kind"] != "found")
    positions = [one["position"] for one in result["differences"]]
    assert positions == sorted(set(positions))
    assert positions[-1] < result["payments"]
    assert (await client.get(f"/reconciliations/{result['id']}")).json() == result
    assert [one["id"] for one in (await client.get("/reconciliations")).json()] == [result["id"]]


@pytest.mark.usefixtures("day")
async def test_finds_a_line_that_someone_changed(client: AsyncClient) -> None:
    file = await get_file(client)
    before = await check(client, file)
    off = {one["reference"] for one in before["differences"]}
    header, *lines = file["content"].splitlines()
    index, line = next(
        (index, line)
        for index, line in enumerate(lines)
        if line.split(",")[0].removeprefix("RRN") not in off
    )
    reference, sent_at, bank, amount = line.split(",")
    lines[index] = ",".join([reference, sent_at, bank, str(float(amount) + 1)])

    after = await check(client, {**file, "content": "\n".join([header, *lines])})

    new = [one for one in after["differences"] if one["reference"] not in off]
    assert [(one["kind"], one["gap"]) for one in new] == [("wrong_amount", "1.00")]


@pytest.mark.usefixtures("day")
async def test_claim_goes_out_once_and_only_as_it_was_shown(
    client: AsyncClient, session: AsyncSession
) -> None:
    file = await get_file(client)
    result = await check(client, file)
    claim = f"/reconciliations/{result['id']}/claim"

    changed = await client.post(claim, json={"claim_hash": "0" * 64})
    assert (changed.status_code, changed.json()["detail"]) == (
        409,
        "the claim has changed since you read it",
    )
    sent = await client.post(claim, json={"claim_hash": result["claim_hash"]})
    assert sent.status_code == 200
    assert sent.json()["claimed_by"] == result["checked_by"]
    for one in sent.json()["differences"]:
        assert one["claimed_in"] == (None if one["kind"] == "found" else result["reference"])
    again = await client.post(claim, json={"claim_hash": result["claim_hash"]})
    assert again.status_code == 409

    # The same file a second time has nothing new in it.
    second = await check(client, file)
    assert second["claim"] is None
    assert len(second["differences"]) == len(result["differences"])
    refused = await client.post(
        f"/reconciliations/{second['id']}/claim", json={"claim_hash": "0" * 64}
    )
    assert (refused.status_code, refused.json()["detail"]) == (409, "there is nothing to claim")
    actions = await session.scalars(
        select(AuditEntry.action).where(AuditEntry.action.like("reconciliation.%"))
    )
    assert Counter(actions) == {
        "reconciliation.checked": 2,
        "reconciliation.claim_approved": 1,
    }
    assert (await audit.verify(session)).is_valid


@pytest.mark.usefixtures("day")
async def test_older_check_of_a_day_cannot_be_claimed(client: AsyncClient) -> None:
    older = await check(client, await get_file(client))
    await check(client, await get_file(client))

    response = await client.post(
        f"/reconciliations/{older['id']}/claim", json={"claim_hash": older["claim_hash"]}
    )

    assert response.status_code == 409
    assert "checked again" in response.json()["detail"]


@pytest.mark.usefixtures("day")
@pytest.mark.parametrize(
    ("content", "problem"),
    [
        ("rrn,sent_at,to_bank,amount\n{ref},{yesterday}T10:00:00+05:00,HBL,5\n", "are ours"),
        ("rrn,sent_at,to_bank,amount\n{ref},{today}T00:00:00+05:00,HBL,5\n", "not over yet"),
        ("hello", "not a settlement file"),
    ],
)
async def test_explains_why_a_file_is_refused(
    client: AsyncClient, content: str, problem: str
) -> None:
    text = (
        content.replace("{ref}", "999999999999")
        .replace("{yesterday}", YESTERDAY.isoformat())
        .replace("{today}", (YESTERDAY + timedelta(days=1)).isoformat())
    )

    response = await client.post("/reconciliations", json={"file_name": "a.csv", "content": text})

    assert response.status_code == 422
    assert problem in response.json()["detail"]
    assert (await client.get("/reconciliations")).json() == []


async def test_unknown_check(client: AsyncClient) -> None:
    missing = f"/reconciliations/{uuid4()}"

    assert (await client.get(missing)).status_code == 404
    response = await client.post(f"{missing}/claim", json={"claim_hash": "0" * 64})
    assert response.status_code == 404


async def test_no_file_without_a_busy_day_or_the_demo(app: FastAPI, client: AsyncClient) -> None:
    assert (await client.get("/demo/settlement-files/raast")).status_code == 404
    app.state.has_demo = True
    assert (await client.get("/demo/settlement-files/raast")).status_code == 409
    assert (await client.get("/demo/settlement-files/wallet")).status_code == 404


@pytest.mark.usefixtures("day")
async def test_compliance_reads_but_does_not_claim(
    client: AsyncClient, sign_in_as: SignInAs
) -> None:
    result = await check(client, await get_file(client))
    await sign_in_as(client, make_user(Role.COMPLIANCE_MANAGER))

    assert (await client.get(f"/reconciliations/{result['id']}")).status_code == 200
    response = await client.post(
        f"/reconciliations/{result['id']}/claim", json={"claim_hash": result["claim_hash"]}
    )
    assert response.status_code == 403
