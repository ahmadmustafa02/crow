import asyncio
from decimal import Decimal
from itertools import permutations
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app import audit
from app.cases.intake import register
from app.correlation.ingest import _find_candidates, ingest
from app.domain.enums import CorrelationOutcome, EventType, PaymentState, SourceSystem
from app.models import AuditEntry, Event, Payment
from app.schemas import EventIn
from tests.factories import complaint_in, event_in, payment

pytestmark = pytest.mark.integration

DEBITED = EventType.DEBITED
FORWARDED = EventType.FORWARDED
CREDITED = EventType.CREDITED
WALLET: dict[str, Any] = {
    "source_system": SourceSystem.WALLET_LEDGER,
    "rrn": None,
    "stan": None,
}


def _json(*events: EventIn) -> list[dict[str, Any]]:
    return [event.model_dump(mode="json") for event in events]


async def _payments(session: AsyncSession) -> list[Payment]:
    return list(await session.scalars(select(Payment).order_by(Payment.first_event_at)))


async def test_stuck_transfer_becomes_one_timeline(client: AsyncClient) -> None:
    events = _json(
        event_in(DEBITED, 0, **WALLET),
        event_in(FORWARDED, 0.1),
        event_in(EventType.TIMED_OUT, 1, response_code="91"),
    )

    responses = [await client.post("/events", json=event) for event in events]

    assert [response.status_code for response in responses] == [201, 201, 201]
    stored = [response.json()["event"] for response in responses]
    assert len({event["payment_id"] for event in stored}) == 1
    assert [event["correlation_outcome"] for event in stored] == [
        "new_timeline",
        "attached",
        "attached",
    ]
    timeline = (await client.get(f"/payments/{stored[0]['payment_id']}/timeline")).json()
    assert [step["state"] for step in timeline["steps"]] == ["sent", "in_transit", "in_transit"]
    assert timeline["payment"]["rrn"] == "634412345678"
    assert timeline["payment"]["outcome_due_at"] == "2026-11-10T09:30:06Z"


async def test_redelivered_event_changes_nothing(
    client: AsyncClient, session: AsyncSession
) -> None:
    [event] = _json(event_in(DEBITED))

    first = await client.post("/events", json=event)
    second = await client.post("/events", json=event)

    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json() == first.json() | {"is_new": False}
    assert await session.scalar(select(func.count()).select_from(Event)) == 1
    assert await session.scalar(select(func.count()).select_from(AuditEntry)) == 1


async def test_batch_accepts_a_repeated_event(client: AsyncClient) -> None:
    [debit] = _json(event_in(DEBITED))

    response = await client.post("/events/batch", json=[debit, debit])

    assert response.status_code == 200
    assert [result["is_new"] for result in response.json()] == [True, False]


@pytest.mark.parametrize("size", [0, 201])
async def test_batch_size_is_limited(client: AsyncClient, size: int) -> None:
    [debit] = _json(event_in(DEBITED))

    assert (await client.post("/events/batch", json=[debit] * size)).status_code == 422


async def test_every_arrival_order_gives_the_same_payment(session: AsyncSession) -> None:
    for order in permutations(
        [(DEBITED, 0.0), (FORWARDED, 0.1), (EventType.FAILED, 1.0), (EventType.REVERSED, 2.0)]
    ):
        savepoint = await session.begin_nested()
        await ingest(session, [event_in(kind, minute) for kind, minute in order])

        [payment] = await _payments(session)
        assert payment.state is PaymentState.REVERSED, order
        assert not payment.has_anomaly, order
        assert payment.outcome_due_at is None, order
        await savepoint.rollback()


async def test_second_debit_with_its_own_reference_is_a_duplicate(session: AsyncSession) -> None:
    await ingest(
        session,
        [
            event_in(DEBITED, 0),
            event_in(FORWARDED, 0.1),
            event_in(CREDITED, 1),
            event_in(DEBITED, 2, rrn="634412349999", stan="004299"),
        ],
    )

    payments = await _payments(session)

    assert [payment.is_duplicate for payment in payments] == [True, True]


async def test_duplicate_flag_clears_once_both_transfers_are_delivered(
    session: AsyncSession,
) -> None:
    second: dict[str, Any] = {"rrn": "634412349999", "stan": "004299"}
    await ingest(
        session,
        [
            event_in(DEBITED, 0),
            event_in(FORWARDED, 0.1),
            event_in(CREDITED, 1),
            event_in(DEBITED, 2, **second),
            event_in(FORWARDED, 2.1, **second),
            event_in(CREDITED, 3, **second),
        ],
    )

    assert [payment.is_duplicate for payment in await _payments(session)] == [False, False]


async def test_different_amount_on_one_reference_is_flagged(session: AsyncSession) -> None:
    await ingest(session, [event_in(DEBITED, 0), event_in(FORWARDED, 1, amount=Decimal("4500"))])

    [payment] = await _payments(session)

    assert payment.has_amount_mismatch
    assert payment.amount == Decimal("45000.00")


async def test_ambiguous_event_is_held_for_review(session: AsyncSession) -> None:
    await ingest(session, [event_in(DEBITED, 0), event_in(DEBITED, 1, rrn="634412349999")])

    [result] = await ingest(session, [event_in(CREDITED, 2, **WALLET)])

    assert result.event.correlation_outcome is CorrelationOutcome.IN_REVIEW
    assert result.event.payment_id is None
    entry = await session.scalar(select(AuditEntry).order_by(AuditEntry.seq.desc()).limit(1))
    assert entry is not None
    assert len(entry.detail["candidate_payment_ids"]) == 2


async def test_ingest_leaves_a_valid_audit_chain(session: AsyncSession) -> None:
    await ingest(session, [event_in(DEBITED, 0), event_in(FORWARDED, 1), event_in(CREDITED, 2)])

    verification = await audit.verify(session)

    assert verification.is_valid
    assert verification.entries_checked == 3


async def test_unknown_payment_is_not_found(client: AsyncClient) -> None:
    missing = "00000000-0000-0000-0000-000000000000"

    assert (await client.get(f"/payments/{missing}/timeline")).status_code == 404


async def test_events_of_one_sender_are_serialised(migrated_database: str) -> None:
    # Two independent transactions; both roll back, so nothing is persisted.
    engine = create_async_engine(migrated_database)
    try:
        async with AsyncSession(engine) as first, AsyncSession(engine) as second:
            await ingest(first, [event_in(DEBITED, 0)])
            blocked = asyncio.create_task(ingest(second, [event_in(FORWARDED, 1)]))
            await asyncio.sleep(0.3)
            assert not blocked.done(), "second event must wait for the first transaction"

            await first.rollback()
            [result] = await asyncio.wait_for(blocked, timeout=5)
            assert result.event.correlation_outcome is CorrelationOutcome.NEW_TIMELINE
            await second.rollback()
    finally:
        await engine.dispose()


async def test_complaint_can_link_to_a_payment_that_is_receiving_an_event(
    migrated_database: str,
) -> None:
    # Waiting here is what would let the two deadlock.
    engine = create_async_engine(migrated_database)
    payment_id = uuid4()
    try:
        async with AsyncSession(engine) as setup, setup.begin():
            setup.add(payment(id=payment_id))
        async with AsyncSession(engine) as first, AsyncSession(engine) as second:
            [candidate] = await _find_candidates(first, event_in(FORWARDED, 1))
            assert candidate.payment.id == payment_id

            registered = await asyncio.wait_for(register(second, complaint_in()), timeout=5)

            assert registered.case.payment_id == payment_id
            await second.rollback()
            await first.rollback()
    finally:
        async with AsyncSession(engine) as cleanup, cleanup.begin():
            await cleanup.execute(delete(Payment).where(Payment.id == payment_id))
        await engine.dispose()
