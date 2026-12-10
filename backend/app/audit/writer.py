"""Appending entries to the audit chain."""

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.chain import GENESIS_HASH, ChainedFields, compute_hash, normalise_detail
from app.models import AuditEntry

ACTOR_PATTERN = re.compile(r"^(user|agent|system):[A-Za-z0-9_.@-]{1,100}$")
"""``user:<id>``, ``agent:<node>`` or ``system:<component>``."""

ACTION_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
"""Dotted, past tense, most general part first: ``case.created``, ``draft.approved``."""

# Arbitrary constant identifying the audit chain's advisory lock.
_CHAIN_LOCK_KEY = 0x0C40_A0D1


async def write(
    session: AsyncSession,
    *,
    actor: str,
    action: str,
    case_id: UUID | None = None,
    detail: Mapping[str, Any] | None = None,
) -> AuditEntry:
    """Append an entry to the audit chain inside the caller's transaction.

    Call this in the same transaction as the state change it records, so the change
    and its audit entry commit or roll back together. This function never commits.

    Appends are serialised with a transaction-scoped advisory lock, held until the
    caller's transaction ends. Write the audit entry as late in the transaction as
    practical to keep that window short.

    The transaction must run at READ COMMITTED (PostgreSQL's default). A stricter level
    keeps the snapshot taken before the lock was acquired, so the writer could miss the
    latest entry; that is rejected rather than risked.
    """
    if not ACTOR_PATTERN.fullmatch(actor):
        raise ValueError(f"invalid audit actor {actor!r}; expected user:, agent: or system:")
    if not ACTION_PATTERN.fullmatch(action):
        raise ValueError(f"invalid audit action {action!r}; expected e.g. 'case.created'")

    normalised_detail = normalise_detail(detail or {})

    isolation = await session.scalar(
        text("SELECT current_setting('transaction_isolation'), pg_advisory_xact_lock(:key)"),
        {"key": _CHAIN_LOCK_KEY},
    )
    if isolation != "read committed":
        raise RuntimeError(f"audit.write requires READ COMMITTED isolation, not {isolation}")

    prev_hash = await session.scalar(
        select(AuditEntry.hash).order_by(AuditEntry.seq.desc()).limit(1)
    )
    prev_hash = prev_hash or GENESIS_HASH

    # Taken under the lock, so timestamps never run backwards along the chain.
    fields = ChainedFields(
        occurred_at=datetime.now(UTC),
        actor=actor,
        action=action,
        case_id=case_id,
        detail=normalised_detail,
    )

    entry = AuditEntry(
        occurred_at=fields.occurred_at,
        actor=fields.actor,
        action=fields.action,
        case_id=fields.case_id,
        detail=dict(fields.detail),
        prev_hash=prev_hash,
        hash=compute_hash(prev_hash, fields),
    )
    session.add(entry)
    await session.flush()
    return entry
