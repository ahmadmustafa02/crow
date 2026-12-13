"""Making evidence packs."""

import asyncio
import hashlib

from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.evidence.document import render
from app.evidence.record import collect
from app.models import Case, EvidencePack, User


async def build_pack(session: AsyncSession, case: Case, requested_by: User) -> EvidencePack:
    """Make a case's PDF, store it and record its hash in the audit log, all or nothing."""
    record = await collect(session, case, requested_by)
    content = await asyncio.to_thread(render, record)
    # TODO(Abdullah): sign the PDF here, before it is hashed (BR-35). Until then the pack
    # says on every page that it is unsigned.
    pack = EvidencePack(
        case_id=case.id,
        created_by=requested_by.id,
        sha256=hashlib.sha256(content).hexdigest(),
        content=content,
    )
    session.add(pack)
    await session.flush()
    await audit.write(
        session,
        actor=f"user:{requested_by.id}",
        action="evidence.exported",
        case_id=case.id,
        detail={
            "pack_id": pack.id,
            "sha256": pack.sha256,
            "is_redacted": True,
            "is_signed": False,
        },
    )
    return pack
