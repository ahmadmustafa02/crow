"""Cases and the evidence for the payment each one is linked to."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.correlation.timeline import load_events
from app.db.session import SessionDep
from app.investigation.baseline import classify
from app.models import Case, Complaint, LinkCandidate, Payment
from app.schemas import BaselineDiagnosis, CaseDetail
from app.schemas import Case as CaseSchema

router = APIRouter(prefix="/cases", tags=["cases"])


@router.get("/{case_id}", responses={status.HTTP_404_NOT_FOUND: {"description": "Case not found"}})
async def get_case(case_id: UUID, session: SessionDep) -> CaseDetail:
    """Return a case with its complaints and the payments they could be about."""
    case = await _get_case(session, case_id)
    complaints = await session.scalars(
        select(Complaint).where(Complaint.case_id == case_id).order_by(Complaint.received_at)
    )
    candidates = await session.scalars(
        select(LinkCandidate)
        .where(LinkCandidate.case_id == case_id)
        .order_by(LinkCandidate.score.desc(), LinkCandidate.payment_id)
    )
    return CaseDetail.model_validate(
        dict(CaseSchema.model_validate(case))
        | {"complaints": complaints.all(), "link_candidates": candidates.all()}
    )


@router.get(
    "/{case_id}/baseline",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Case not found"},
        status.HTTP_409_CONFLICT: {"description": "Case is not linked to a payment"},
    },
)
async def get_baseline(case_id: UUID, session: SessionDep) -> BaselineDiagnosis:
    """Return the rule baseline's label for the case's payment, as of now."""
    case = await _get_case(session, case_id)
    if case.payment_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="case is not linked to a payment")
    payment = await session.get_one(Payment, case.payment_id)
    events = await load_events(session, [payment.id])
    return BaselineDiagnosis.model_validate(
        classify(payment, events[payment.id], datetime.now(UTC))
    )


async def _get_case(session: AsyncSession, case_id: UUID) -> Case:
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="case not found")
    return case
