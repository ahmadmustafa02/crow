"""Everything an evidence pack says about a case."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.audit import ChainVerification
from app.correlation.state_machine import Step, replay
from app.correlation.timeline import load_events
from app.models import Approval, AuditEntry, Case, Complaint, DraftedAction, Payment, User


@dataclass(frozen=True, slots=True)
class CaseRecord:
    case: Case
    complaints: Sequence[Complaint]
    payment: Payment | None
    steps: Sequence[Step]
    drafts: Sequence[DraftedAction]
    """Oldest first."""
    approvals: Sequence[Approval]
    audit_entries: Sequence[AuditEntry]
    chain: ChainVerification
    staff: Mapping[UUID, User]
    requested_by: User
    collected_at: datetime


async def collect(session: AsyncSession, case: Case, requested_by: User) -> CaseRecord:
    """Read a case with all its evidence, and check the audit chain it rests on."""
    complaints = await session.scalars(
        select(Complaint)
        .where(Complaint.case_id == case.id)
        .order_by(Complaint.received_at, Complaint.id)
    )
    payment = await session.get(Payment, case.payment_id) if case.payment_id else None
    events = (await load_events(session, [payment.id]))[payment.id] if payment else []
    drafts = await session.scalars(
        select(DraftedAction)
        .where(DraftedAction.case_id == case.id)
        .order_by(DraftedAction.created_at, DraftedAction.id)
    )
    approvals = await session.scalars(
        select(Approval)
        .join(DraftedAction)
        .where(DraftedAction.case_id == case.id)
        .order_by(Approval.decided_at, Approval.id)
    )
    entries = await session.scalars(
        select(AuditEntry).where(AuditEntry.case_id == case.id).order_by(AuditEntry.seq)
    )
    staff = await session.scalars(select(User))
    return CaseRecord(
        case=case,
        complaints=complaints.all(),
        payment=payment,
        steps=replay(payment.rail, events) if payment else [],
        drafts=drafts.all(),
        approvals=approvals.all(),
        audit_entries=entries.all(),
        chain=await audit.verify(session),
        staff={user.id: user for user in staff},
        requested_by=requested_by,
        collected_at=datetime.now(UTC),
    )
