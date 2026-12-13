"""The deadline board: Functional Test 3 row 1 of the design specification."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import CaseStatus, ComplaintChannel, SlaCategory
from app.models import Case, Complaint
from tests.integration.api_desk import ApiDesk

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


async def _case(
    session: AsyncSession, name: str, deadline: timedelta, amount: int, age: int = 1
) -> None:
    received_at = NOW - timedelta(days=30, minutes=age)
    case = Case(
        status=CaseStatus.AWAITING_LINK_REVIEW,
        sla_category=SlaCategory.CATEGORY_B,
        received_at=received_at,
        deadline_at=NOW + deadline,
    )
    session.add(case)
    await session.flush()
    session.add(
        Complaint(
            case_id=case.id,
            customer_reference=name,
            channel=ComplaintChannel.PHONE,
            received_at=received_at,
            sla_category=SlaCategory.CATEGORY_B,
            text="It has not arrived.",
            amount=Decimal(amount),
        )
    )
    await session.flush()


async def test_most_urgent_case_comes_first(client: AsyncClient, session: AsyncSession) -> None:
    # Whole weeks, so that weekends cannot change the order.
    week = timedelta(weeks=1)
    await _case(session, "later", 3 * week, 900)
    await _case(session, "small", 2 * week, 100)
    await _case(session, "breached", -week, 1)
    await _case(session, "large, newer", 2 * week, 500, age=1)
    await _case(session, "large, older", 2 * week, 500, age=9)

    cases = (await client.get("/cases")).json()

    assert [case["customer_reference"] for case in cases] == [
        "breached",
        "large, older",
        "large, newer",
        "small",
        "later",
    ]
    assert cases[0]["sla_band"] == "breached"
    assert cases[0]["remaining_seconds"] < 0
    assert cases[1]["rail"] is None


async def test_case_moves_from_open_to_finished(api_desk: ApiDesk) -> None:
    await api_desk.open_case()
    client = api_desk.client
    [waiting] = (await client.get("/cases")).json()
    assert waiting["status"] == "awaiting_approval"
    assert waiting["labels"] == ["stuck"]
    assert waiting["tier"] == 1
    assert waiting["rail"] == "onelink_ibft"
    assert Decimal(waiting["amount"]) == 45_000
    assert (await client.get(f"/cases/{api_desk.case_id}/summary")).json()["id"] == waiting["id"]

    await api_desk.decide("approve", await api_desk.draft())
    await api_desk.run()

    assert (await client.get("/cases")).json() == []
    [finished] = (await client.get("/cases", params={"show": "finished"})).json()
    assert finished["id"] == api_desk.case_id
    assert finished["closed_at"] is not None


async def test_empty_board_and_unknown_case(client: AsyncClient) -> None:
    assert (await client.get("/cases")).json() == []
    assert (await client.get(f"/cases/{uuid4()}/summary")).status_code == 404
