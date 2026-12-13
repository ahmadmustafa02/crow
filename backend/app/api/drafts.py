"""Drafted replies, and people's decisions on them."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.current_user import CurrentUserDep
from app.approvals import service
from app.approvals.service import Approver
from app.db.session import SessionDep
from app.models import Approval, Case, DraftedAction, User
from app.schemas.drafted_reply import ApproveReply, Decision, DraftedReply, RejectReply

router = APIRouter(tags=["drafts"])

_STATUS_CODES: dict[type[service.DecisionRefusedError], int] = {
    service.ActionNotFoundError: status.HTTP_404_NOT_FOUND,
    service.NotAllowedError: status.HTTP_403_FORBIDDEN,
    service.OutOfDateError: status.HTTP_409_CONFLICT,
    service.InvalidRejectionError: status.HTTP_422_UNPROCESSABLE_CONTENT,
}
_REFUSALS: dict[int | str, dict[str, str]] = {
    status.HTTP_403_FORBIDDEN: {"description": "This person may not decide on it"},
    status.HTTP_404_NOT_FOUND: {"description": "Reply not found"},
    status.HTTP_409_CONFLICT: {"description": "The text has changed or is already decided"},
}


def _approver(user: CurrentUserDep) -> Approver:
    return Approver(user.id, user.role)


ApproverDep = Annotated[Approver, Depends(_approver)]


@router.get(
    "/cases/{case_id}/drafts",
    responses={status.HTTP_404_NOT_FOUND: {"description": "Case not found"}},
)
async def list_drafts(case_id: UUID, session: SessionDep) -> list[DraftedReply]:
    """List every reply drafted for a case, newest first."""
    if await session.get(Case, case_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="case not found")
    actions = await session.scalars(
        select(DraftedAction)
        .where(DraftedAction.case_id == case_id)
        .order_by(DraftedAction.created_at.desc(), DraftedAction.id)
    )
    return [await _with_decisions(session, action) for action in actions.all()]


@router.post("/drafts/{draft_id}/approve", responses=_REFUSALS)
async def approve_draft(
    draft_id: UUID, body: ApproveReply, approver: ApproverDep, session: SessionDep
) -> DraftedReply:
    """Approve exactly the text that was shown. It is sent once no approval is missing."""
    with _refusals_as_http():
        action = await service.approve(session, draft_id, approver, body.content_hash)
    return await _with_decisions(session, action)


@router.post("/drafts/{draft_id}/reject", responses=_REFUSALS)
async def reject_draft(
    draft_id: UUID, body: RejectReply, approver: ApproverDep, session: SessionDep
) -> DraftedReply:
    """Discard a draft, with a reason. The case is drafted again or handled by a person."""
    with _refusals_as_http():
        action = await service.reject(
            session,
            draft_id,
            approver,
            body.content_hash,
            reason=body.reason,
            comment=body.comment,
        )
    return await _with_decisions(session, action)


@contextmanager
def _refusals_as_http() -> Iterator[None]:
    try:
        yield
    except service.DecisionRefusedError as error:
        raise HTTPException(_STATUS_CODES[type(error)], detail=str(error)) from error


async def _with_decisions(session: AsyncSession, action: DraftedAction) -> DraftedReply:
    rows = await session.execute(
        select(Approval, User.name)
        .join(User, User.id == Approval.approver_id)
        .where(Approval.action_id == action.id)
        .order_by(Approval.decided_at, Approval.id)
    )
    decisions = [
        Decision(
            approver_id=approval.approver_id,
            approver_name=name,
            decision=approval.decision,
            reason=approval.reason,
            comment=approval.comment,
            decided_at=approval.decided_at,
        )
        for approval, name in rows
    ]
    fields = DraftedReply.model_fields.keys() - {"decisions"}
    return DraftedReply.model_validate(
        {name: getattr(action, name) for name in fields} | {"decisions": decisions}
    )
