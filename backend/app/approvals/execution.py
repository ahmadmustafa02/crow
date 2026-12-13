"""Sending a reply once, and only with the approvals it needs."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.approvals.content import content_hash, payment_fingerprint
from app.approvals.delivery import ReplyDelivery
from app.correlation.timeline import load_events
from app.domain.enums import ActionStatus, ApprovalDecision, CaseStatus
from app.models import Approval, Case, Complaint, DraftedAction, Payment


class NotApprovedError(Exception):
    """The stored reply is not covered by the approvals on record. Nothing was sent."""


async def execute(session: AsyncSession, action_id: UUID, delivery: ReplyDelivery) -> bool:
    """Deliver an approved reply and resolve its case. Repeating it sends nothing more.

    Returns ``False`` without sending if the payment has changed since the reply was drafted.
    The reply is then superseded and the case is back under investigation.
    """
    action = await session.get_one(
        DraftedAction, action_id, with_for_update={"key_share": True}, populate_existing=True
    )
    if action.status in (ActionStatus.SENT, ActionStatus.SUPERSEDED):
        return action.status is ActionStatus.SENT
    await _require_approval(session, action)

    case = await session.get_one(
        Case, action.case_id, with_for_update={"key_share": True}, populate_existing=True
    )
    if not await _is_current(session, action, case):
        action.status = ActionStatus.SUPERSEDED
        case.status = CaseStatus.INVESTIGATING
        await session.flush()
        await audit.write(
            session,
            actor="system:execution",
            action="draft.superseded",
            case_id=case.id,
            detail={"action_id": action.id, "reason": "the payment changed"},
        )
        return False

    complaint = (
        await session.scalars(
            select(Complaint)
            .where(Complaint.case_id == action.case_id)
            .order_by(Complaint.received_at.desc(), Complaint.id)
            .limit(1)
        )
    ).one()
    await delivery.deliver(action.id, action.channel, complaint.customer_reference, action.content)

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
    return True


async def _is_current(session: AsyncSession, action: DraftedAction, case: Case) -> bool:
    """Whether the payment is still as it was when the reply was drafted."""
    if case.payment_id is None:
        return False
    # The full row lock also stops new events from being stored for this payment, so none
    # can slip in between this check and the sending.
    payment = await session.get_one(
        Payment, case.payment_id, with_for_update=True, populate_existing=True
    )
    events = (await load_events(session, [payment.id]))[payment.id]
    return payment_fingerprint(payment, events) == action.payment_fingerprint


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
