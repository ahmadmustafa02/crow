"""Recording a person's decision on a drafted reply."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.domain.enums import (
    ActionStatus,
    ApprovalDecision,
    CaseStatus,
    RejectionReason,
    Role,
)
from app.models import Approval, Case, DraftedAction

_APPROVER_ROLES = frozenset({Role.OFFICER, Role.SENIOR_APPROVER})
_UNDECIDED = frozenset({ActionStatus.AWAITING_APPROVAL, ActionStatus.AWAITING_SENIOR_APPROVAL})

# BR-10.
_MIN_OTHER_COMMENT = 10

# BR-24, counted over a rolling day. Each rejection leads to one new draft.
_MAX_REDRAFTS_PER_DAY = 3


@dataclass(frozen=True, slots=True)
class Approver:
    id: UUID
    role: Role


class DecisionRefusedError(Exception):
    """The decision was not recorded. The message is safe to show to the user."""


class ActionNotFoundError(DecisionRefusedError):
    pass


class NotAllowedError(DecisionRefusedError):
    """This person may not make this decision."""


class OutOfDateError(DecisionRefusedError):
    """The person decided on something that has changed or is already decided."""


class InvalidRejectionError(DecisionRefusedError):
    pass


async def approve(
    session: AsyncSession, action_id: UUID, approver: Approver, content_hash: str
) -> DraftedAction:
    """Approve the exact content that hashes to ``content_hash``.

    Tier 1 becomes ready to send. Tier 2 first waits for a different senior approver
    (BR-8). Nothing is sent here: the paused agent run does that once it resumes.
    """
    action, case = await _open_action(session, action_id, approver, content_hash)

    if action.status is ActionStatus.AWAITING_SENIOR_APPROVAL:
        if approver.role is not Role.SENIOR_APPROVER:
            raise NotAllowedError("a senior approver has to give the second approval")
        if await _has_decided(session, action, approver):
            raise NotAllowedError("the second approval has to come from a different person")

    if action.status is ActionStatus.AWAITING_APPROVAL and action.tier_triggers:
        action.status = ActionStatus.AWAITING_SENIOR_APPROVAL
        case.status = CaseStatus.AWAITING_SENIOR_APPROVAL
    else:
        action.status = ActionStatus.APPROVED
        case.status = CaseStatus.EXECUTING

    await _record(session, action, approver, ApprovalDecision.APPROVE)
    return action


async def reject(
    session: AsyncSession,
    action_id: UUID,
    approver: Approver,
    content_hash: str,
    *,
    reason: RejectionReason,
    comment: str | None = None,
) -> DraftedAction:
    """Discard the draft and send the case back to be investigated and drafted again."""
    comment = (comment or "").strip() or None
    if reason is RejectionReason.OTHER and len(comment or "") < _MIN_OTHER_COMMENT:
        raise InvalidRejectionError(
            f"explain the reason in at least {_MIN_OTHER_COMMENT} characters"
        )
    action, case = await _open_action(session, action_id, approver, content_hash)
    if (
        action.status is ActionStatus.AWAITING_SENIOR_APPROVAL
        and approver.role is not Role.SENIOR_APPROVER
    ):
        raise NotAllowedError("a senior approver has to decide this one")
    if await _has_decided(session, action, approver):
        raise NotAllowedError("you have already decided on this reply")

    redrafts = await _recent_rejections(session, case)
    action.status = ActionStatus.REJECTED
    case.status = (
        CaseStatus.INVESTIGATING if redrafts < _MAX_REDRAFTS_PER_DAY else CaseStatus.MANUAL_HANDLING
    )
    await _record(
        session, action, approver, ApprovalDecision.REJECT, reason=reason, comment=comment
    )
    return action


async def _open_action(
    session: AsyncSession, action_id: UUID, approver: Approver, content_hash: str
) -> tuple[DraftedAction, Case]:
    """Lock the action and check that this person may decide on this content now."""
    if approver.role not in _APPROVER_ROLES:
        raise NotAllowedError("your role cannot decide on replies")
    action = await session.get(
        DraftedAction, action_id, with_for_update={"key_share": True}, populate_existing=True
    )
    if action is None:
        raise ActionNotFoundError("reply not found")
    if action.status not in _UNDECIDED:
        raise OutOfDateError("this reply has already been decided")
    if content_hash != action.content_hash:
        raise OutOfDateError("the reply has changed since you opened it")
    case = await session.get_one(
        Case, action.case_id, with_for_update={"key_share": True}, populate_existing=True
    )
    return action, case


async def _has_decided(session: AsyncSession, action: DraftedAction, approver: Approver) -> bool:
    statement = select(Approval.id).where(
        Approval.action_id == action.id, Approval.approver_id == approver.id
    )
    return await session.scalar(statement) is not None


async def _recent_rejections(session: AsyncSession, case: Case) -> int:
    statement = (
        select(func.count())
        .select_from(Approval)
        .join(DraftedAction)
        .where(
            DraftedAction.case_id == case.id,
            Approval.decision == ApprovalDecision.REJECT,
            Approval.decided_at > datetime.now(UTC) - timedelta(days=1),
        )
    )
    return await session.scalar(statement) or 0


async def _record(
    session: AsyncSession,
    action: DraftedAction,
    approver: Approver,
    decision: ApprovalDecision,
    *,
    reason: RejectionReason | None = None,
    comment: str | None = None,
) -> None:
    session.add(
        Approval(
            action_id=action.id,
            approver_id=approver.id,
            decision=decision,
            content_hash=action.content_hash,
            reason=reason,
            comment=comment,
        )
    )
    await session.flush()
    await audit.write(
        session,
        actor=f"user:{approver.id}",
        action="draft.approved" if decision is ApprovalDecision.APPROVE else "draft.rejected",
        case_id=action.case_id,
        detail={
            "action_id": action.id,
            "content_hash": action.content_hash,
            "role": approver.role,
            "status": action.status,
            "reason": reason,
        },
    )
