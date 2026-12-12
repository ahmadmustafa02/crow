"""Storing events and correlating them into payments."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.correlation.rules import MATCH_WINDOW, REFERENCE_LIFETIME, STAN_LIFETIME
from app.correlation.scoring import Candidate, decide
from app.correlation.timeline import flags_of, load_events, refresh, refresh_duplicates
from app.db.locks import lock_keys
from app.domain.enums import CorrelationOutcome, PaymentState
from app.models import Event, Payment
from app.schemas import EventIn

_ACTOR = "system:correlation"


@dataclass(frozen=True, slots=True)
class Ingested:
    event: Event
    is_new: bool
    """False when the source had already delivered this event."""


async def ingest(session: AsyncSession, events: Sequence[EventIn]) -> list[Ingested]:
    """Store and correlate events in the order given, inside the caller's transaction.

    Redelivered events return the stored one and change nothing. Results are in the same
    order as ``events``.
    """
    # Two events of one payment arriving together must not each start a timeline, so
    # work that could touch the same payment is serialised.
    await lock_keys(session, {key for event in events for key in _lock_keys(event)})

    results = []
    audit_details = []
    for event_in in events:
        stored = await session.scalar(
            select(Event).where(
                Event.source_system == event_in.source_system,
                Event.source_event_id == event_in.source_event_id,
            )
        )
        if stored is not None:
            results.append(Ingested(stored, is_new=False))
            continue
        event, detail = await _correlate(session, event_in)
        results.append(Ingested(event, is_new=True))
        audit_details.append(detail)

    # Last, because the first entry locks the audit chain until the transaction ends.
    for detail in audit_details:
        await audit.write(session, actor=_ACTOR, action="event.ingested", detail=detail)
    return results


async def _correlate(session: AsyncSession, event_in: EventIn) -> tuple[Event, dict[str, Any]]:
    candidates = await _find_candidates(session, event_in)
    decision = decide(event_in, candidates)

    payment = decision.payment
    if decision.outcome is CorrelationOutcome.NEW_TIMELINE:
        payment = _new_payment(event_in)
        session.add(payment)
        await session.flush()

    event = Event(
        **event_in.model_dump(),
        raw_payload_sha256=hashlib.sha256(event_in.raw_payload.encode()).hexdigest(),
        payment_id=payment.id if payment else None,
        correlation_outcome=decision.outcome,
        correlation_score=decision.score,
        correlation_signals=sorted(signal.value for signal in decision.signals),
    )
    session.add(event)
    await session.flush()

    detail: dict[str, Any] = {
        "event_id": event.id,
        "event_type": event.event_type,
        "outcome": event.correlation_outcome,
        "score": event.correlation_score,
        "signals": event.correlation_signals,
    }
    if payment is None:
        detail["candidate_payment_ids"] = [candidate.payment.id for candidate in candidates]
    else:
        refresh(payment, (await load_events(session, [payment.id]))[payment.id])
        await refresh_duplicates(session, payment)
        await session.flush()
        detail |= {
            "payment_id": payment.id,
            "payment_state": payment.state,
            "payment_flags": flags_of(payment),
        }
    return event, detail


async def _find_candidates(session: AsyncSession, event: EventIn) -> list[Candidate]:
    window = MATCH_WINDOW[event.rail]
    same_sender = Payment.sender_account == event.sender_account
    conditions = [
        and_(
            same_sender,
            Payment.first_event_at <= event.occurred_at + window,
            Payment.last_event_at >= event.occurred_at - window,
        )
    ]
    if event.stan is not None:
        # Every institution numbers its own traces, so a STAN means nothing without the sender.
        conditions.append(
            and_(
                same_sender,
                Payment.stan == event.stan,
                Payment.first_event_at <= event.occurred_at + STAN_LIFETIME,
                Payment.last_event_at >= event.occurred_at - STAN_LIFETIME,
            )
        )
    references = [
        column == value
        for column, value in (
            (Payment.rrn, event.rrn),
            (Payment.end_to_end_id, event.end_to_end_id),
        )
        if value is not None
    ]
    if references:
        conditions.append(
            and_(
                or_(*references),
                Payment.first_event_at <= event.occurred_at + REFERENCE_LIFETIME,
                Payment.last_event_at >= event.occurred_at - REFERENCE_LIFETIME,
            )
        )

    payments = list(
        await session.scalars(
            select(Payment)
            .where(Payment.rail == event.rail, or_(*conditions))
            .order_by(Payment.id)
            # The stuck sweep updates payments too; hold the rows so neither overwrites
            # the other, and reload them in case it ran since they were last read.
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
    )
    recorded = await load_events(session, [payment.id for payment in payments])
    return [
        Candidate(
            payment,
            frozenset((known.source_system, known.event_type) for known in recorded[payment.id]),
        )
        for payment in payments
    ]


def _new_payment(event: EventIn) -> Payment:
    """Start a timeline. ``refresh`` fills in everything else from the stored event."""
    return Payment(
        rail=event.rail,
        state=PaymentState.SENT,
        amount=event.amount,
        sender_account=event.sender_account,
        sender_institution=event.sender_institution,
        first_event_at=event.occurred_at,
        last_event_at=event.occurred_at,
    )


def _lock_keys(event: EventIn) -> list[str]:
    references = (("rrn", event.rrn), ("end_to_end_id", event.end_to_end_id))
    return [
        f"event:{event.source_system}:{event.source_event_id}",
        f"sender:{event.sender_account}",
        *(f"{name}:{value}" for name, value in references if value is not None),
    ]
