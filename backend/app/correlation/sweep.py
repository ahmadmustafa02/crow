"""Flagging payments that have gone too long without an outcome (BR-14).

Every other flag changes when an event arrives. A payment becomes stuck precisely
because none does, so this one needs a clock.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import audit
from app.models import Payment

# Bounds how long one transaction holds its row locks and the audit chain.
_BATCH_SIZE = 200


async def flag_stuck(session: AsyncSession, now: datetime, limit: int = _BATCH_SIZE) -> int:
    """Flag up to ``limit`` overdue payments and return how many were flagged."""
    payments = list(
        await session.scalars(
            select(Payment)
            .where(Payment.outcome_due_at <= now, Payment.is_stuck.is_(False))
            .order_by(Payment.outcome_due_at)
            .limit(limit)
            # A locked payment is receiving an event right now, or another process is
            # flagging it. Either way the next sweep sees the result.
            .with_for_update(skip_locked=True, key_share=True)
        )
    )
    for payment in payments:
        payment.is_stuck = True
    await session.flush()
    for payment in payments:
        await audit.write(
            session,
            actor="system:correlation",
            action="payment.flagged_stuck",
            detail={
                "payment_id": payment.id,
                "payment_state": payment.state,
                "outcome_due_at": payment.outcome_due_at,
            },
        )
    return len(payments)


async def sweep_stuck(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Flag every payment that is overdue now, one committed batch at a time."""
    flagged = _BATCH_SIZE
    while flagged == _BATCH_SIZE:
        async with sessionmaker.begin() as session:
            flagged = await flag_stuck(session, datetime.now(UTC))
