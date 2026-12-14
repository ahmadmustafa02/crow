"""The investigator's read-only tools.

They reach only the payments of the account the case is about, whatever the model asks for,
so text hidden in a complaint cannot make it look into anyone else's (BR-49). Account numbers
and references never leave this module: results say whether they agree instead.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.correlation.duplicates import Movements, is_duplicate, movements_of
from app.correlation.rules import PAKISTAN_TIME, STUCK_AFTER
from app.correlation.state_machine import in_order, outcome_due_at
from app.correlation.timeline import flags_of, load_events
from app.domain.enums import EventType, PaymentState
from app.domain.institutions import name_of
from app.models import Event, Payment

_MAX_FOUND = 10

SETTLED = frozenset({PaymentState.CREDITED, PaymentState.REVERSED})
"""The money reached the recipient or went back, so the payment cannot be stuck."""


class UnknownPaymentError(Exception):
    """The model asked for a payment it has not been shown."""


class PaymentRecords:
    """What one investigation may read, and what it has read so far.

    Payments and events get short IDs, ``P1`` for the case's own payment and ``E1`` for its
    first event. A model copies those reliably, and a UUID less so.
    """

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        payment: Payment,
        events: Sequence[Event],
    ) -> None:
        self._sessionmaker = sessionmaker
        self._payment = payment
        self._own_events = events
        self._payments: dict[str, Payment] = {}
        self._events: dict[str, Event] = {}
        self._name(payment)

    @property
    def payments_seen(self) -> dict[str, UUID]:
        return {name: payment.id for name, payment in self._payments.items()}

    def find_event(self, name: str) -> Event | None:
        """Return an event the model was shown, or ``None`` if it made the ID up."""
        return self._events.get(name)

    def is_credited_late(self) -> bool:
        """Whether the case's own payment was credited after it was due (BR-14)."""
        due_at = outcome_due_at(self._payment.rail, self._own_events)
        credited_at = min(
            (
                event.occurred_at
                for event in self._own_events
                if event.event_type is EventType.CREDITED
            ),
            default=None,
        )
        return due_at is not None and credited_at is not None and credited_at > due_at

    def is_returned(self) -> bool:
        return any(event.event_type is EventType.REVERSED for event in self._own_events)

    def is_charged_twice(self, cited: Iterable[Event]) -> bool:
        """Whether the debits among these events are one transfer charged twice (BR-15)."""
        charged = {event.payment_id for event in cited if event.event_type is EventType.DEBITED}
        own = self._payment
        if own.id not in charged:
            return False
        others = [
            self._movements(payment)
            for payment in self._payments.values()
            if payment.id in charged - {own.id}
            and payment.amount == own.amount
            and payment.beneficiary_account == own.beneficiary_account
            and own.beneficiary_account is not None
        ]
        return is_duplicate(self._movements(own), others)

    def is_other_charge_settled(self, cited: Iterable[Event]) -> bool:
        """Whether one of the other payments among these events was credited or returned."""
        others = {event.payment_id for event in cited} - {self._payment.id}
        return any(
            payment.id in others and payment.state in SETTLED for payment in self._payments.values()
        )

    def _movements(self, payment: Payment) -> Movements:
        events = (event for event in self._events.values() if event.payment_id == payment.id)
        return movements_of(payment.id, payment.state, events)

    async def get_timeline(self, name: str) -> dict[str, Any]:
        """Describe everything the records say about one payment, oldest first."""
        payment = self._payments.get(name)
        if payment is None:
            raise UnknownPaymentError(name)
        events = self._own_events
        if payment is not self._payment:
            async with self._sessionmaker() as session:
                events = (await load_events(session, [payment.id]))[payment.id]
        ordered = in_order(events)
        due_at = outcome_due_at(payment.rail, ordered)
        return self._describe(name, payment) | {
            "outcome_due_by": format_moment(due_at) if due_at else None,
            "minutes_allowed": int(STUCK_AFTER[payment.rail].total_seconds() // 60),
            "events": [self._describe_event(event) for event in ordered],
        }

    async def search_payments(self, within_hours: int) -> dict[str, Any]:
        """List the other payments from the same account around the same time, nearest first."""
        started = self._payment.first_event_at
        reach = timedelta(hours=within_hours)
        distance = func.abs(func.extract("epoch", Payment.first_event_at - started))
        async with self._sessionmaker() as session:
            found = await session.scalars(
                select(Payment)
                .where(
                    Payment.sender_account == self._payment.sender_account,
                    Payment.id != self._payment.id,
                    Payment.first_event_at.between(started - reach, started + reach),
                )
                .order_by(distance, Payment.id)
                .limit(_MAX_FOUND)
            )
        return {
            "payments": [self._describe(self._name(payment), payment) for payment in found.all()]
        }

    def _name(self, payment: Payment) -> str:
        for name, known in self._payments.items():
            if known.id == payment.id:
                return name
        name = f"P{len(self._payments) + 1}"
        self._payments[name] = payment
        return name

    def _describe(self, name: str, payment: Payment) -> dict[str, Any]:
        own = self._payment
        recipient = payment.beneficiary_institution
        description = {
            "id": name,
            "rail": payment.rail,
            "state": payment.state,
            "amount": _rupees(payment),
            "from": name_of(payment.sender_institution),
            "to": name_of(recipient) if recipient else None,
            "started": format_moment(payment.first_event_at),
            # The sweep raises the stuck flag a little late. The timeline shows it at once.
            "flags": [flag for flag in flags_of(payment) if flag != "stuck"],
        }
        if payment is own:
            return description
        gap = abs(payment.first_event_at - own.first_event_at)
        return description | {
            "minutes_apart": int(gap.total_seconds() // 60),
            "same_amount": payment.amount == own.amount,
            "same_recipient": (
                payment.beneficiary_account == own.beneficiary_account
                if payment.beneficiary_account and own.beneficiary_account
                else "unknown"
            ),
        }

    def _describe_event(self, event: Event) -> dict[str, Any]:
        name = next((key for key, known in self._events.items() if known.id == event.id), None)
        if name is None:
            name = f"E{len(self._events) + 1}"
            self._events[name] = event
        return {
            "id": name,
            "type": event.event_type,
            "at": format_moment(event.occurred_at),
            "amount": _rupees(event),
            "reported_by": event.source_system,
            "response_code": event.response_code,
        }


def _rupees(item: Payment | Event) -> str:
    return f"PKR {item.amount:,.2f}"


def format_moment(value: datetime) -> str:
    """Write a time so that redaction does not take it for an account number."""
    return f"{value.astimezone(PAKISTAN_TIME):%d %b %Y, %H:%M:%S}"
