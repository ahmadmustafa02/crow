"""Keeping a payment row in step with its events."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.correlation.duplicates import Movements, is_duplicate, movements_of
from app.correlation.rules import DUPLICATE_WINDOW
from app.correlation.state_machine import in_order, outcome_due_at, replay
from app.domain.enums import EventType
from app.models import Event, Payment


async def load_events(
    session: AsyncSession, payment_ids: Iterable[UUID]
) -> defaultdict[UUID, list[Event]]:
    events: defaultdict[UUID, list[Event]] = defaultdict(list)
    for event in await session.scalars(select(Event).where(Event.payment_id.in_(payment_ids))):
        if event.payment_id is not None:
            events[event.payment_id].append(event)
    return events


def refresh(payment: Payment, events: Sequence[Event]) -> None:
    """Recompute everything on the payment that follows from its own events."""
    ordered = in_order(events)
    steps = replay(payment.rail, ordered)

    payment.state = steps[-1].state
    payment.has_anomaly = any(step.is_anomaly for step in steps)
    payment.has_amount_mismatch = len({event.amount for event in ordered}) > 1

    # The debit is what the customer actually lost, so it defines the payment's amount.
    debit = next((event for event in ordered if event.event_type is EventType.DEBITED), None)
    payment.amount = (debit or ordered[0]).amount

    # Sources know different things about a payment; take each detail from the first
    # event that has it.
    payment.beneficiary_account = _first(event.beneficiary_account for event in ordered)
    payment.beneficiary_institution = _first(event.beneficiary_institution for event in ordered)
    payment.rrn = _first(event.rrn for event in ordered)
    payment.stan = _first(event.stan for event in ordered)
    payment.end_to_end_id = _first(event.end_to_end_id for event in ordered)
    payment.first_event_at = ordered[0].occurred_at
    payment.last_event_at = ordered[-1].occurred_at

    if payment.state.is_terminal:
        payment.outcome_due_at = None
        payment.is_stuck = False
    else:
        # Only the sweep raises the stuck flag. History loaded in bulk is already past
        # its deadline, and would otherwise be flagged and cleared event by event.
        due_at = outcome_due_at(payment.rail, ordered)
        if due_at != payment.outcome_due_at:
            payment.is_stuck = False
        payment.outcome_due_at = due_at


async def refresh_duplicates(session: AsyncSession, payment: Payment) -> None:
    """Recompute the duplicate flag on the payment and on those it may duplicate."""
    if payment.beneficiary_account is None:
        payment.is_duplicate = is_duplicate(await _movements(session, payment), [])
        return

    # Twice the window: a neighbour's flag also depends on the neighbour's neighbours.
    reach = 2 * DUPLICATE_WINDOW
    related = list(
        await session.scalars(
            select(Payment)
            .where(
                Payment.sender_account == payment.sender_account,
                Payment.beneficiary_account == payment.beneficiary_account,
                Payment.amount == payment.amount,
                Payment.first_event_at <= payment.last_event_at + reach,
                Payment.last_event_at >= payment.first_event_at - reach,
            )
            .order_by(Payment.id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
    )
    events = await load_events(session, [member.id for member in related])
    movements = {
        member.id: movements_of(member.id, member.state, events[member.id]) for member in related
    }
    for member in related:
        if member.id == payment.id or _overlaps(member, payment):
            others = [other for key, other in movements.items() if key != member.id]
            member.is_duplicate = is_duplicate(movements[member.id], others)


def _overlaps(member: Payment, payment: Payment) -> bool:
    return (
        member.first_event_at <= payment.last_event_at + DUPLICATE_WINDOW
        and member.last_event_at >= payment.first_event_at - DUPLICATE_WINDOW
    )


async def _movements(session: AsyncSession, payment: Payment) -> Movements:
    events = await load_events(session, [payment.id])
    return movements_of(payment.id, payment.state, events[payment.id])


def _first[T](values: Iterable[T | None]) -> T | None:
    return next((value for value in values if value is not None), None)


def flags_of(payment: Payment) -> list[str]:
    """Names of the payment's raised flags, for the audit log."""
    return [
        name
        for name, is_raised in (
            ("stuck", payment.is_stuck),
            ("duplicate", payment.is_duplicate),
            ("amount_mismatch", payment.has_amount_mismatch),
            ("anomaly", payment.has_anomaly),
        )
        if is_raised
    ]
