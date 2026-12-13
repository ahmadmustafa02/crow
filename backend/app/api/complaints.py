"""Complaint intake."""

from fastapi import APIRouter, Response, status

from app.cases.intake import register
from app.db.session import SessionDep
from app.schemas import ComplaintIn, RegisteredComplaint

router = APIRouter(prefix="/complaints", tags=["complaints"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_200_OK: {"model": RegisteredComplaint, "description": "Already submitted"}
    },
)
async def register_complaint(
    complaint_in: ComplaintIn, response: Response, session: SessionDep
) -> RegisteredComplaint:
    """Register a complaint, open or join a case, and link the case to its payment.

    Safe to retry when ``external_id`` is given.
    """
    result = await register(session, complaint_in)
    if not result.is_new:
        response.status_code = status.HTTP_200_OK
    return RegisteredComplaint.model_validate(result)
