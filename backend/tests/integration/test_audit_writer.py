import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app import audit
from app.audit.chain import GENESIS_HASH, ChainedFields, compute_hash
from app.domain.enums import CaseStatus, SlaCategory
from app.models import AuditEntry, Case

pytestmark = pytest.mark.integration


async def _stored_entries(session: AsyncSession) -> list[AuditEntry]:
    # Expire first so the rows are reloaded exactly as PostgreSQL returns them.
    session.expire_all()
    return list(await session.scalars(select(AuditEntry).order_by(AuditEntry.seq)))


def _recomputed_hash(entry: AuditEntry) -> str:
    fields = ChainedFields(
        occurred_at=entry.occurred_at,
        actor=entry.actor,
        action=entry.action,
        case_id=entry.case_id,
        detail=entry.detail,
    )
    return compute_hash(entry.prev_hash, fields)


async def test_entries_form_a_chain_from_genesis(session: AsyncSession) -> None:
    first = await audit.write(session, actor="system:correlation", action="payment.flagged_stuck")
    second = await audit.write(session, actor="user:officer-7", action="draft.approved")

    assert first.prev_hash == GENESIS_HASH
    assert second.prev_hash == first.hash
    assert second.seq > first.seq


async def test_hash_can_be_recomputed_from_stored_row(session: AsyncSession) -> None:
    case = Case(
        status=CaseStatus.NEW,
        sla_category=SlaCategory.CATEGORY_A,
        received_at=datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
    )
    session.add(case)
    await session.flush()
    detail: dict[str, Any] = {
        "amount": Decimal("45000.00"),
        "confidence": 0.94,
        "large": 1e20,
        "note": "رقم نہیں ملی",
        "cited_events": ["e1", "e2"],
        "nested": {"retries": 2, "ok": True, "reason": None},
    }

    await audit.write(
        session, actor="agent:investigator", action="diagnosis.recorded", case_id=case.id
    )
    await audit.write(
        session, actor="agent:verifier", action="draft.verified", case_id=case.id, detail=detail
    )

    entries = await _stored_entries(session)
    assert [_recomputed_hash(entry) for entry in entries] == [entry.hash for entry in entries]


async def test_entry_rolls_back_with_the_callers_transaction(session: AsyncSession) -> None:
    savepoint = await session.begin_nested()
    await audit.write(session, actor="system:sla", action="case.breached")
    await savepoint.rollback()

    assert await _stored_entries(session) == []
    entry = await audit.write(session, actor="system:sla", action="case.breached")
    assert entry.prev_hash == GENESIS_HASH


@pytest.mark.parametrize(
    ("actor", "action"),
    [
        ("investigator", "diagnosis.recorded"),
        ("robot:investigator", "diagnosis.recorded"),
        ("agent:investigator", "recorded"),
        ("agent:investigator", "Diagnosis.Recorded"),
    ],
)
async def test_malformed_actor_or_action_is_rejected(
    session: AsyncSession, actor: str, action: str
) -> None:
    with pytest.raises(ValueError, match="invalid audit"):
        await audit.write(session, actor=actor, action=action)

    assert await _stored_entries(session) == []


async def test_concurrent_writers_are_serialised(migrated_database: str) -> None:
    # Two independent transactions; both roll back, so nothing is persisted.
    engine = create_async_engine(migrated_database)
    try:
        async with (
            engine.connect() as first_connection,
            engine.connect() as second_connection,
        ):
            first = AsyncSession(bind=first_connection)
            second = AsyncSession(bind=second_connection)
            await audit.write(first, actor="system:test", action="writer.first")

            blocked = asyncio.create_task(
                audit.write(second, actor="system:test", action="writer.second")
            )
            await asyncio.sleep(0.3)
            assert not blocked.done(), "second writer must wait for the first transaction"

            await first.rollback()
            entry = await asyncio.wait_for(blocked, timeout=5)
            assert entry.prev_hash == GENESIS_HASH
            await second.rollback()
    finally:
        await engine.dispose()


@pytest.mark.parametrize("isolation_level", ["REPEATABLE READ", "SERIALIZABLE"])
async def test_stricter_isolation_is_rejected(migrated_database: str, isolation_level: str) -> None:
    engine = create_async_engine(migrated_database, isolation_level=isolation_level)
    try:
        async with engine.connect() as connection:
            session = AsyncSession(bind=connection)
            with pytest.raises(RuntimeError, match="requires READ COMMITTED"):
                await audit.write(session, actor="system:test", action="writer.rejected")
            await session.rollback()
    finally:
        await engine.dispose()
