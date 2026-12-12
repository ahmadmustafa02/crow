"""Cases and the evidence for the payment each one is linked to."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.db.session import SessionDep
from app.models import Case, Complaint, LinkCandidate
from app.schemas import Case as CaseSchema
from app.schemas import CaseDetail

router = APIRouter(prefix="/cases", tags=["cases"])


@router.get("/{case_id}", responses={status.HTTP_404_NOT_FOUND: {"description": "Case not found"}})
async def get_case(case_id: UUID, session: SessionDep) -> CaseDetail:
    """Return a case with its complaints and the payments they could be about."""
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="case not found")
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
