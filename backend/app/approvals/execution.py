"""Sending a reply once, and only with the approvals it needs."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.approvals.content import content_hash
from app.approvals.delivery import ReplyDelivery
from app.domain.enums import ActionStatus, ApprovalDecision, CaseStatus
from app.models import Approval, Case, Complaint, DraftedAction


class NotApprovedError(Exception):
    """The stored reply is not covered by the approvals on record. Nothing was sent."""


async def execute(session: AsyncSession, action_id: UUID, delivery: ReplyDelivery) -> None:
    """Deliver an approved reply and resolve its case. Repeating it sends nothing more."""
    action = await session.get_one(
        DraftedAction, action_id, with_for_update={"key_share": True}, populate_existing=True
    )
    if action.status is ActionStatus.SENT:
        return
    await _require_approval(session, action)

    complaint = (
        await session.scalars(
            select(Complaint)
            .where(Complaint.case_id == action.case_id)
            .order_by(Complaint.received_at.desc(), Complaint.id)
            .limit(1)
        )
    ).one()
    await delivery.deliver(action.id, action.channel, complaint.customer_reference, action.content)

    case = await session.get_one(Case, action.case_id, with_for_update={"key_share": True})
    action.status = ActionStatus.SENT
    case.status = CaseStatus.RESOLVED
    case.closed_at = datetime.now(UTC)
    await session.flush()
    await audit.write(
        session,
        actor="system:execution",
        action="reply.sent",
        case_id=case.id,
        detail={"action_id": action.id, "content_hash": action.content_hash},
    )
    await audit.write(session, actor="system:execution", action="case.resolved", case_id=case.id)


async def _require_approval(session: AsyncSession, action: DraftedAction) -> None:
    """Check the approvals themselves, not just the status that should follow from them.

    The hash is computed again from what is about to be sent, so a reply edited in the
    database after it was approved is not sent either (BR-28).
    """
    current = content_hash(action.case_id, action.channel, action.content)
    approvers = set(
        await session.scalars(
            select(Approval.approver_id).where(
                Approval.action_id == action.id,
                Approval.decision == ApprovalDecision.APPROVE,
                Approval.content_hash == current,
            )
        )
    )
    if action.status is not ActionStatus.APPROVED or len(approvers) < action.tier:
        raise NotApprovedError(f"reply {action.id} has no valid approval for its content")
