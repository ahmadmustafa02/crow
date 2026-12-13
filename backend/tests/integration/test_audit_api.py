from datetime import UTC, datetime
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.audit.chain import GENESIS_HASH
from app.domain.enums import SlaCategory
from app.models import AuditEntry, Case

pytestmark = pytest.mark.integration


async def _write_entries(session: AsyncSession, count: int) -> list[AuditEntry]:
    return [
        await audit.write(
            session, actor="system:test", action="test.recorded", detail={"index": index}
        )
        for index in range(count)
    ]


async def _tamper(session: AsyncSession, statement: str, seq: int) -> None:
    """Change the log the way someone with direct database access could."""
    await session.execute(text("ALTER TABLE audit_log DISABLE TRIGGER USER"))
    await session.execute(text(statement), {"seq": seq})


async def test_empty_chain_is_valid(client: AsyncClient) -> None:
    response = await client.get("/audit/verify")

    assert response.status_code == 200
    assert response.json() == {
        "is_valid": True,
        "entries_checked": 0,
        "head_hash": GENESIS_HASH,
        "broken_seq": None,
        "reason": None,
    }


async def test_untouched_chain_is_valid(client: AsyncClient, session: AsyncSession) -> None:
    entries = await _write_entries(session, 5)

    body = (await client.get("/audit/verify")).json()

    assert body["is_valid"] is True
    assert body["entries_checked"] == 5
    assert body["head_hash"] == entries[-1].hash


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET actor = 'user:mallory' WHERE seq = :seq",
        "UPDATE audit_log SET action = 'draft.approved' WHERE seq = :seq",
        "UPDATE audit_log SET detail = '{\"index\": 99}' WHERE seq = :seq",
        "UPDATE audit_log SET occurred_at = occurred_at + interval '1 us' WHERE seq = :seq",
    ],
)
async def test_edited_entry_is_pinpointed(
    client: AsyncClient, session: AsyncSession, statement: str
) -> None:
    entries = await _write_entries(session, 5)
    await _tamper(session, statement, entries[2].seq)

    body = (await client.get("/audit/verify")).json()

    assert body == {
        "is_valid": False,
        "entries_checked": 3,
        "head_hash": entries[1].hash,
        "broken_seq": entries[2].seq,
        "reason": "content_changed",
    }


async def test_removed_entry_breaks_the_link(client: AsyncClient, session: AsyncSession) -> None:
    entries = await _write_entries(session, 5)
    await _tamper(session, "DELETE FROM audit_log WHERE seq = :seq", entries[2].seq)

    body = (await client.get("/audit/verify")).json()

    assert body["is_valid"] is False
    assert body["broken_seq"] == entries[3].seq
    assert body["reason"] == "link_broken"


async def test_case_entries_are_listed_in_order(client: AsyncClient, session: AsyncSession) -> None:
    case = Case(
        sla_category=SlaCategory.CATEGORY_A, received_at=datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    )
    session.add(case)
    await session.flush()
    await audit.write(session, actor="system:intake", action="case.created", case_id=case.id)
    await _write_entries(session, 1)
    await audit.write(session, actor="user:officer-7", action="draft.approved", case_id=case.id)

    response = await client.get(f"/cases/{case.id}/audit")

    assert response.status_code == 200
    assert [entry["action"] for entry in response.json()] == ["case.created", "draft.approved"]


async def test_unknown_case_is_not_found(client: AsyncClient) -> None:
    response = await client.get(f"/cases/{uuid4()}/audit")

    assert response.status_code == 404
