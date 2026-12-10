"""The database itself enforces the integrity rules, whatever code talks to it."""

import hashlib
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import EventType, PaymentState, Rail, SourceSystem
from app.models import Event, Payment

pytestmark = pytest.mark.integration

OCCURRED_AT = datetime(2026, 12, 10, 9, 5, tzinfo=UTC)


def _event(raw_payload: str = '{"f39":"91"}', **overrides: object) -> Event:
    fields: dict[str, object] = {
        "source_system": SourceSystem.ONELINK,
        "source_event_id": f"1L-{uuid4()}",
        "rail": Rail.ONELINK_IBFT,
        "event_type": EventType.TIMED_OUT,
        "occurred_at": OCCURRED_AT,
        "amount": Decimal("45000.00"),
        "sender_account": "03001234567",
        "sender_institution": "JAZZCASH",
        "raw_payload": raw_payload,
        "raw_payload_sha256": hashlib.sha256(raw_payload.encode()).hexdigest(),
    }
    fields.update(overrides)
    return Event(**fields)


async def _insert(session: AsyncSession, *rows: object) -> None:
    session.add_all(rows)
    await session.flush()


async def test_event_with_mismatched_digest_is_rejected(session: AsyncSession) -> None:
    with pytest.raises(IntegrityError, match="raw_payload_sha256_matches"):
        async with session.begin_nested():
            await _insert(session, _event(raw_payload_sha256="0" * 64))


async def test_redelivered_source_event_is_rejected(session: AsyncSession) -> None:
    first = _event()
    await _insert(session, first)

    with pytest.raises(IntegrityError, match="uq_events_source_system_source_event_id"):
        async with session.begin_nested():
            await _insert(session, _event(source_event_id=first.source_event_id))


async def test_event_raw_payload_cannot_be_changed(session: AsyncSession) -> None:
    event = _event()
    await _insert(session, event)
    tampered = '{"f39":"00"}'

    with pytest.raises(DBAPIError, match="event raw payloads are immutable"):
        async with session.begin_nested():
            await session.execute(
                update(Event)
                .where(Event.id == event.id)
                .values(
                    raw_payload=tampered,
                    raw_payload_sha256=hashlib.sha256(tampered.encode()).hexdigest(),
                )
            )


async def test_event_can_be_attached_to_a_payment(session: AsyncSession) -> None:
    event = _event()
    payment = Payment(
        rail=Rail.ONELINK_IBFT,
        state=PaymentState.IN_TRANSIT,
        amount=Decimal("45000.00"),
        sender_account="03001234567",
        sender_institution="JAZZCASH",
        first_event_at=OCCURRED_AT,
        last_event_at=OCCURRED_AT,
    )
    await _insert(session, event, payment)

    await session.execute(update(Event).where(Event.id == event.id).values(payment_id=payment.id))


async def test_event_cannot_be_deleted(session: AsyncSession) -> None:
    event = _event()
    await _insert(session, event)

    with pytest.raises(DBAPIError, match="event raw payloads are immutable"):
        async with session.begin_nested():
            await session.execute(delete(Event).where(Event.id == event.id))


async def test_audit_chain_cannot_fork(session: AsyncSession) -> None:
    insert = text(
        "INSERT INTO audit_log (occurred_at, actor, action, detail, prev_hash, hash) "
        "VALUES (now(), 'system:test', 'test.recorded', '{}', :prev, :hash)"
    )
    await session.execute(insert, {"prev": "0" * 64, "hash": "a" * 64})

    with pytest.raises(IntegrityError, match="uq_audit_log_prev_hash"):
        async with session.begin_nested():
            await session.execute(insert, {"prev": "0" * 64, "hash": "b" * 64})


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET actor = 'user:mallory'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ],
)
async def test_audit_log_rejects_changes(session: AsyncSession, statement: str) -> None:
    await session.execute(
        text(
            "INSERT INTO audit_log (occurred_at, actor, action, detail, prev_hash, hash) "
            "VALUES (now(), 'system:test', 'test.recorded', '{}', :prev, :hash)"
        ),
        {"prev": "0" * 64, "hash": "a" * 64},
    )

    with pytest.raises(DBAPIError, match="audit_log is append-only"):
        async with session.begin_nested():
            await session.execute(text(statement))
