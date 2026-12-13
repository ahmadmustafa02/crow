"""Builders for test data. Each default is one 1LINK transfer of PKR 45,000."""

import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import count
from typing import Any
from uuid import uuid4

from app.domain.enums import (
    ComplaintChannel,
    CorrelationOutcome,
    EventType,
    PaymentState,
    Rail,
    Role,
    SlaCategory,
    SourceSystem,
)
from app.models import Complaint, Event, Payment, User
from app.schemas import ComplaintIn, EventIn

START = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)
SENDER = "03001234567"
BENEFICIARY = "PK36HABB0000001123456702"

_sequence = count(1)


def at(minutes: float) -> datetime:
    return START + timedelta(minutes=minutes)


def event_in(event_type: EventType, minutes: float = 0, **overrides: Any) -> EventIn:
    fields: dict[str, Any] = {
        "source_system": SourceSystem.ONELINK,
        "source_event_id": f"EV-{next(_sequence)}",
        "rail": Rail.ONELINK_IBFT,
        "event_type": event_type,
        "occurred_at": at(minutes),
        "amount": Decimal("45000.00"),
        "sender_account": SENDER,
        "sender_institution": "JAZZCASH",
        "beneficiary_account": BENEFICIARY,
        "beneficiary_institution": "HBL",
        "rrn": "634412345678",
        "stan": "004211",
        "raw_payload": "{}",
    }
    return EventIn(**(fields | overrides))


def event(event_type: EventType, minutes: float = 0, **overrides: Any) -> Event:
    """An unsaved event that has not been matched to a payment."""
    fields = event_in(event_type, minutes, **overrides)
    return Event(
        **fields.model_dump(),
        raw_payload_sha256=hashlib.sha256(fields.raw_payload.encode()).hexdigest(),
        correlation_outcome=CorrelationOutcome.IN_REVIEW,
    )


def payment(**overrides: Any) -> Payment:
    """An unsaved payment whose only event so far was at ``START``."""
    fields: dict[str, Any] = {
        "id": uuid4(),
        "rail": Rail.ONELINK_IBFT,
        "state": PaymentState.SENT,
        "amount": Decimal("45000.00"),
        "sender_account": SENDER,
        "sender_institution": "JAZZCASH",
        "beneficiary_account": BENEFICIARY,
        "beneficiary_institution": "HBL",
        "rrn": "634412345678",
        "stan": "004211",
        "first_event_at": START,
        "last_event_at": START,
    }
    return Payment(**(fields | overrides))


def complaint_in(**overrides: Any) -> ComplaintIn:
    """A complaint, made a day later, that states every detail of the default transfer."""
    fields: dict[str, Any] = {
        "customer_reference": "CUS-208817",
        "channel": ComplaintChannel.IN_APP,
        "received_at": START + timedelta(days=1),
        "sla_category": SlaCategory.CATEGORY_A,
        "text": "I sent Rs 45,000 to my brother and it never arrived.",
        "amount": Decimal("45000.00"),
        "transaction_at": START,
        "sender_account": SENDER,
        "beneficiary_account": BENEFICIARY,
        "counterparty_institution": "HBL",
    }
    return ComplaintIn(**(fields | overrides))


def complaint(**overrides: Any) -> Complaint:
    """An unsaved complaint, for tests that need no database."""
    return Complaint(**complaint_in(**overrides).model_dump())


def user(role: Role = Role.OFFICER, **overrides: Any) -> User:
    """A member of staff who cannot sign in with any password."""
    identifier = uuid4()
    fields = {
        "id": identifier,
        "email": f"{identifier}@crow.test",
        "name": "Hira Javed",
        "role": role,
        "password_hash": "unusable",
    }
    return User(**(fields | overrides))
