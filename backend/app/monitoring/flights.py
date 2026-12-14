"""Reading from the timelines how payments to other banks are doing."""

from datetime import datetime, timedelta

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import EventType, Rail
from app.models import Event, Payment
from app.monitoring.routes import Flight, Route

_RAILS = (Rail.ONELINK_IBFT, Rail.RAAST)
"""The rails that lead to other banks."""

# A timeout is the switch reporting that there was no answer, so it is not one.
_ANSWERS = (EventType.CREDITED, EventType.FAILED, EventType.REVERSED)

# Records that arrive long after the fact, such as a batch, say nothing about right now.
_LATEST_ARRIVAL = timedelta(minutes=2)

# The last column is null while a payment has no answer, which ``min`` does not show in its type.
type FlightRows = Select[Payment, datetime, datetime]


def flights_query() -> FlightRows:
    """Select payments with when they were sent and when they were answered."""
    sent_at = func.min(Event.occurred_at).filter(Event.event_type == EventType.FORWARDED)
    answered_at = func.min(Event.occurred_at).filter(Event.event_type.in_(_ANSWERS))
    return (
        select(Payment, sent_at, answered_at)
        .join(Event, Event.payment_id == Payment.id)
        .where(Payment.beneficiary_institution.is_not(None))
        .group_by(Payment.id)
        .having(sent_at.is_not(None))
    )


async def recent_flights(session: AsyncSession, since: datetime) -> list[Flight]:
    """Return the payments sent to other banks since then, as they happened."""
    return await read_flights(
        session,
        flights_query().where(
            Payment.rail.in_(_RAILS),
            Payment.first_event_at >= since,
            Payment.created_at <= Payment.first_event_at + _LATEST_ARRIVAL,
        ),
    )


async def read_flights(session: AsyncSession, query: FlightRows) -> list[Flight]:
    return [
        Flight(
            payment_id=payment.id,
            route=Route(payment.rail, payment.beneficiary_institution or ""),
            amount=payment.amount,
            sent_at=sent_at,
            answered_at=answered_at,
        )
        for payment, sent_at, answered_at in await session.execute(query)
    ]
