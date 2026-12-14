from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.analytics.queries import CaseStage, count_failures, count_rails, measure_stages
from app.domain.enums import CaseStatus, DiagnosisLabel, Rail, Role, SlaCategory
from app.models import Case, Payment
from tests.factories import START
from tests.factories import payment as make_payment
from tests.factories import user as make_user
from tests.integration.api_desk import ApiDesk
from tests.integration.conftest import SignInAs

pytestmark = pytest.mark.integration

type Json = dict[str, Any]

NOW = datetime.now(UTC)
STUCK = DiagnosisLabel.STUCK
DUPLICATE = DiagnosisLabel.DUPLICATE
REVERSED = DiagnosisLabel.REVERSED


async def _figures(client: AsyncClient, days: int = 30) -> Json:
    response = await client.get("/analytics", params={"days": days})
    assert response.status_code == 200, response.text
    figures: Json = response.json()
    return figures


def _by(name: str, items: list[Json]) -> dict[str, Json]:
    return {item[name]: item for item in items}


async def _payment(session: AsyncSession, rail: Rail, *, days_ago: float = 1, **flags: Any) -> UUID:
    started = NOW - timedelta(days=days_ago)
    payment: Payment = make_payment(
        rail=rail, first_event_at=started, last_event_at=started, **flags
    )
    session.add(payment)
    await session.flush()
    return payment.id


async def _case(
    session: AsyncSession,
    *findings: tuple[DiagnosisLabel, ...],
    payment_id: UUID | None = None,
    days_ago: float = 1,
    resolved_after: timedelta | None = None,
) -> None:
    received_at = NOW - timedelta(days=days_ago)
    case = Case(
        status=CaseStatus.RESOLVED if resolved_after else CaseStatus.MANUAL_HANDLING,
        sla_category=SlaCategory.CATEGORY_A,
        received_at=received_at,
        payment_id=payment_id,
        closed_at=received_at + resolved_after if resolved_after else None,
    )
    session.add(case)
    await session.flush()
    for labels in findings:
        await audit.write(
            session,
            actor="agent:investigator",
            action="diagnosis.recorded",
            case_id=case.id,
            detail={"labels": labels},
        )


@pytest.fixture
async def manager(visitor: AsyncClient, session: AsyncSession, sign_in_as: SignInAs) -> AsyncClient:
    await sign_in_as(visitor, make_user(Role.COMPLIANCE_MANAGER))
    return visitor


async def test_failures_are_counted_by_each_cases_latest_finding(
    manager: AsyncClient, session: AsyncSession
) -> None:
    await _case(session, (STUCK,))
    await _case(session, (STUCK,), (REVERSED,))
    await _case(session, (DUPLICATE, STUCK))
    await _case(session)
    await _case(session, (STUCK,), days_ago=40)

    figures = await _figures(manager)

    assert figures["cases"] == {"received": 4, "linked": 0, "diagnosed": 3}
    assert {item["label"]: item["cases"] for item in figures["failures"]} == {
        "stuck": 2,
        "reversed": 1,
        "credited_late": 0,
        "duplicate": 1,
        "no_fault": 0,
    }
    longer = await _figures(manager, days=60)
    assert _by("label", longer["failures"])["stuck"]["cases"] == 3


async def test_rails_count_complaints_and_stuck_payments(
    manager: AsyncClient, session: AsyncSession
) -> None:
    complained = await _payment(session, Rail.RAAST, is_stuck=True)
    await _payment(session, Rail.RAAST)
    await _payment(session, Rail.WALLET)
    await _payment(session, Rail.WALLET, days_ago=40, is_stuck=True)
    await _case(session, payment_id=complained)
    await _case(session, payment_id=complained)

    figures = await _figures(manager)

    assert figures["cases"]["linked"] == 2
    assert figures["rails"] == [
        {"rail": "onelink_ibft", "cases": 0, "payments": 0, "stuck_payments": 0},
        {"rail": "raast", "cases": 2, "payments": 2, "stuck_payments": 1},
        {"rail": "wallet", "cases": 0, "payments": 1, "stuck_payments": 0},
    ]


async def test_times_are_the_median_and_the_ninetieth_percentile(
    manager: AsyncClient, session: AsyncSession
) -> None:
    for hours in range(1, 12):
        await _case(session, resolved_after=timedelta(hours=hours))
    await _case(session)

    stages = _by("stage", (await _figures(manager))["stages"])

    assert list(stages) == ["finding", "draft", "approval", "resolution"]
    assert stages["resolution"]["cases"] == 11
    assert stages["resolution"]["median_seconds"] == 6 * 3600
    assert stages["resolution"]["p90_seconds"] == 10 * 3600
    assert stages["draft"] == {
        "stage": "draft",
        "cases": 0,
        "median_seconds": None,
        "p90_seconds": None,
    }


async def test_figures_follow_a_case_to_its_approval(
    api_desk: ApiDesk, session: AsyncSession, sign_in_as: SignInAs
) -> None:
    async def reached() -> dict[CaseStage, int]:
        return {item.stage: item.cases for item in await measure_stages(session, START)}

    await sign_in_as(api_desk.client, make_user(Role.SENIOR_APPROVER))
    await api_desk.open_case(amount=128_500)
    draft = await api_desk.draft()
    waiting = {"finding": 1, "draft": 1, "approval": 0, "resolution": 0}
    assert await reached() == waiting

    # A reply about this much money is tier 2, so one approval is not enough.
    await api_desk.decide("approve", draft)
    assert await reached() == waiting

    await sign_in_as(api_desk.client, make_user(Role.SENIOR_APPROVER))
    await api_desk.decide("approve", draft)
    await api_desk.run()

    assert await reached() == dict.fromkeys(CaseStage, 1)
    [stuck, *_] = await count_failures(session, START)
    assert (stuck.label, stuck.cases) == (DiagnosisLabel.STUCK, 1)
    [ibft, *_] = await count_rails(session, START)
    assert (ibft.cases, ibft.payments) == (1, 1)


async def test_no_cases_is_no_error(manager: AsyncClient) -> None:
    figures = await _figures(manager)

    assert figures["cases"] == {"received": 0, "linked": 0, "diagnosed": 0}


@pytest.mark.parametrize("days", [0, 367, "all"])
async def test_unusable_period_is_rejected(manager: AsyncClient, days: object) -> None:
    assert (await manager.get("/analytics", params={"days": str(days)})).status_code == 422
