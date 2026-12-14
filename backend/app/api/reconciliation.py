"""Finding missing money: a rail's settlement file against our own payments."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.current_user import CurrentUserDep
from app.db.session import SessionDep
from app.models import Case, Reconciliation, ReconciliationDifference, User
from app.reconciliation import checks
from app.reconciliation.settlement_file import UnreadableFileError
from app.schemas.reconciliation import (
    ApproveClaim,
    Check,
    CheckSummary,
    FileDifference,
    SettlementFileIn,
)

router = APIRouter(prefix="/reconciliations", tags=["reconciliation"])

_SHOWN = 20
_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"description": "Check not found"}
}


@router.get("")
async def list_checks(session: SessionDep) -> list[CheckSummary]:
    """List the latest checks, newest first."""
    rows = await session.scalars(
        select(Reconciliation).order_by(Reconciliation.number.desc()).limit(_SHOWN)
    )
    return [_summarise(check) for check in rows]


@router.get("/{check_id}", responses=_NOT_FOUND)
async def get_check(check_id: UUID, session: SessionDep) -> Check:
    """Return a check with every payment that does not agree."""
    check = await session.get(Reconciliation, check_id)
    if check is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="check not found")
    return await _describe(session, check)


@router.post("", status_code=status.HTTP_201_CREATED)
async def check_file(file: SettlementFileIn, user: CurrentUserDep, session: SessionDep) -> Check:
    """Compare a settlement file with our payments of its day."""
    try:
        check = await checks.check_file(
            session,
            file_name=file.file_name,
            content=file.content,
            user_id=user.id,
            now=datetime.now(UTC),
        )
    except UnreadableFileError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)) from error
    return await _describe(session, check)


@router.post(
    "/{check_id}/claim",
    responses=_NOT_FOUND
    | {status.HTTP_409_CONFLICT: {"description": "Changed, already sent or out of date"}},
)
async def approve_claim(
    check_id: UUID, body: ApproveClaim, user: CurrentUserDep, session: SessionDep
) -> Check:
    """Approve exactly the claim that was shown, and send it to the rail."""
    try:
        check = await checks.approve_claim(
            session,
            check_id,
            user_id=user.id,
            claim_hash=body.claim_hash,
            delivery=checks.MockClaimDelivery(),
        )
    except checks.CheckNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except checks.ClaimRefusedError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    return await _describe(session, check)


def _summarise(check: Reconciliation) -> CheckSummary:
    return CheckSummary(
        id=check.id,
        reference=_reference(check.number),
        rail=check.rail,
        day=check.day,
        checked_at=check.checked_at,
        payments=check.payments,
        agreed=check.agreed,
    )


async def _describe(session: AsyncSession, check: Reconciliation) -> Check:
    claimed_in = aliased(Reconciliation)
    rows = await session.execute(
        select(ReconciliationDifference, claimed_in.number, Case.id)
        .outerjoin(claimed_in, claimed_in.id == ReconciliationDifference.claimed_in)
        .outerjoin(Case, Case.payment_id == ReconciliationDifference.payment_id)
        .where(ReconciliationDifference.reconciliation_id == check.id)
        .order_by(ReconciliationDifference.position, Case.number)
    )
    # A payment can have several cases, and then the latest one counts.
    differences = {
        one.id: FileDifference(
            id=one.id,
            position=one.position,
            kind=one.kind,
            reference=one.reference,
            bank=one.bank,
            sent_at=one.sent_at,
            our_amount=one.our_amount,
            file_amount=one.file_amount,
            gap=one.gap,
            claimed_in=_reference(claim_number) if claim_number else None,
            case_id=case_id,
        )
        for one, claim_number, case_id in rows
    }
    checked_by = await session.get_one(User, check.checked_by)
    claimed_by = await session.get_one(User, check.claimed_by) if check.claimed_by else None
    return Check(
        **_summarise(check).model_dump(),
        file_name=check.file_name,
        checked_by=checked_by.name,
        amount=check.amount,
        gap=sum((one.gap for one in differences.values()), Decimal(0)),
        differences=list(differences.values()),
        claim=check.claim,
        claim_hash=check.claim_hash,
        claimed_at=check.claimed_at,
        claimed_by=claimed_by.name if claimed_by else None,
    )


def _reference(number: int) -> str:
    return f"CHK-{number:04d}"
