import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.correlation.ingest import ingest
from app.correlation.sweep import flag_stuck
from app.domain.enums import EventType
from app.models import AuditEntry, Payment
from tests.factories import at, event_in

pytestmark = pytest.mark.integration

DUE_AT = 31
"""A 1LINK payment forwarded at minute 1 is due 30 minutes later."""


@pytest.fixture
async def payment(session: AsyncSession) -> Payment:
    await ingest(session, [event_in(EventType.DEBITED, 0), event_in(EventType.FORWARDED, 1)])
    return (await session.scalars(select(Payment))).one()


async def _audited_flags(session: AsyncSession) -> int:
    statement = select(func.count()).where(AuditEntry.action == "payment.flagged_stuck")
    return await session.scalar(statement) or 0


async def test_payment_is_flagged_once_when_due(session: AsyncSession, payment: Payment) -> None:
    assert await flag_stuck(session, at(DUE_AT - 0.01)) == 0
    assert await flag_stuck(session, at(DUE_AT)) == 1
    assert await flag_stuck(session, at(DUE_AT + 1)) == 0

    assert payment.is_stuck
    assert await _audited_flags(session) == 1


async def test_outcome_clears_the_flag(session: AsyncSession, payment: Payment) -> None:
    await flag_stuck(session, at(DUE_AT))

    await ingest(session, [event_in(EventType.CREDITED, 60)])

    assert not payment.is_stuck
    assert await flag_stuck(session, at(120)) == 0


async def test_flag_survives_an_event_that_is_not_an_outcome(
    session: AsyncSession, payment: Payment
) -> None:
    await flag_stuck(session, at(DUE_AT))

    await ingest(session, [event_in(EventType.TIMED_OUT, 32)])

    assert payment.is_stuck


async def test_flag_clears_when_the_switch_leg_moves_the_deadline(session: AsyncSession) -> None:
    await ingest(session, [event_in(EventType.DEBITED, 0)])
    payment = (await session.scalars(select(Payment))).one()
    await flag_stuck(session, at(30))

    await ingest(session, [event_in(EventType.FORWARDED, 29)])

    assert not payment.is_stuck
    assert payment.outcome_due_at == at(59)


async def test_payment_that_never_moved_money_is_not_flagged(session: AsyncSession) -> None:
    await ingest(session, [event_in(EventType.INITIATED, 0)])

    assert await flag_stuck(session, at(600)) == 0


async def test_batches_are_limited(session: AsyncSession) -> None:
    for index in range(3):
        reference = {"rrn": f"63441234000{index}", "stan": f"00000{index}"}
        await ingest(session, [event_in(EventType.DEBITED, index * 20, **reference)])

    assert await flag_stuck(session, at(600), limit=2) == 2
    assert await flag_stuck(session, at(600), limit=2) == 1
