"""Checking the audit chain against what PostgreSQL has stored."""

from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.chain import GENESIS_HASH, ChainedFields, compute_hash
from app.models import AuditEntry

_FETCH_SIZE = 1000


class ChainBreak(StrEnum):
    CONTENT_CHANGED = "content_changed"
    """The entry's fields no longer produce its stored hash."""
    LINK_BROKEN = "link_broken"
    """The entry does not follow the one before it: an entry was removed, inserted or moved."""


@dataclass(frozen=True, slots=True)
class ChainVerification:
    entries_checked: int
    """Entries read, including the broken one if there is one."""
    head_hash: str
    """Hash of the last entry that verified, or the genesis hash for an empty chain."""
    broken_seq: int | None = None
    reason: ChainBreak | None = None

    @property
    def is_valid(self) -> bool:
        return self.broken_seq is None


async def verify(session: AsyncSession) -> ChainVerification:
    """Walk the whole chain in order and stop at the first entry that does not verify.

    The chain alone cannot show that its newest entries were cut off, because what is
    left is still a valid chain. Detecting that needs the head hash to be recorded
    somewhere outside this database.
    """
    columns = (
        AuditEntry.seq,
        AuditEntry.occurred_at,
        AuditEntry.actor,
        AuditEntry.action,
        AuditEntry.case_id,
        AuditEntry.detail,
        AuditEntry.prev_hash,
        AuditEntry.hash,
    )
    # One streamed statement reads one snapshot, so concurrent appends cannot disturb it.
    rows = await session.stream(
        select(*columns).order_by(AuditEntry.seq), execution_options={"yield_per": _FETCH_SIZE}
    )

    head_hash = GENESIS_HASH
    checked = 0
    try:
        async for row in rows:
            checked += 1
            fields = ChainedFields(
                occurred_at=row.occurred_at,
                actor=row.actor,
                action=row.action,
                case_id=row.case_id,
                detail=row.detail,
            )
            reason: ChainBreak | None = None
            if row.prev_hash != head_hash:
                reason = ChainBreak.LINK_BROKEN
            elif compute_hash(row.prev_hash, fields) != row.hash:
                reason = ChainBreak.CONTENT_CHANGED
            if reason is not None:
                return ChainVerification(checked, head_hash, row.seq, reason)
            head_hash = row.hash
    finally:
        await rows.close()

    return ChainVerification(checked, head_hash)
