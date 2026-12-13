"""The deadline board: which cases there are and how urgent each one is."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.board.summary import CaseSummary, finished_cases, open_cases, summarise
from app.db.session import SessionDep
from app.models import Case
from app.schemas import format_case_reference
from app.schemas.case_summary import CaseSummary as CaseSummarySchema

router = APIRouter(prefix="/cases", tags=["board"])


@router.get("")
async def list_cases(
    session: SessionDep, show: Literal["open", "finished"] = "open"
) -> list[CaseSummarySchema]:
    """List the open cases, most urgent first, or the latest finished ones."""
    summaries = await (open_cases(session) if show == "open" else finished_cases(session))
    return [_describe(summary) for summary in summaries]


@router.get(
    "/{case_id}/summary",
    responses={status.HTTP_404_NOT_FOUND: {"description": "Case not found"}},
)
async def get_summary(case_id: UUID, session: SessionDep) -> CaseSummarySchema:
    """Return one case as the board shows it."""
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="case not found")
    [summary] = await summarise(session, [case])
    return _describe(summary)


def _describe(summary: CaseSummary) -> CaseSummarySchema:
    case, complaint, payment, draft = (
        summary.case,
        summary.complaint,
        summary.payment,
        summary.draft,
    )
    return CaseSummarySchema(
        id=case.id,
        reference=format_case_reference(case.number),
        status=case.status,
        customer_reference=complaint.customer_reference,
        channel=complaint.channel,
        amount=summary.amount,
        rail=payment.rail if payment else None,
        sender_institution=payment.sender_institution if payment else None,
        beneficiary_institution=(
            payment.beneficiary_institution if payment else complaint.counterparty_institution
        ),
        labels=draft.diagnosis["labels"] if draft else [],
        tier=draft.tier if draft else None,
        sla_category=case.sla_category,
        received_at=case.received_at,
        closed_at=case.closed_at,
        deadline_at=summary.clock.deadline,
        sla_band=summary.clock.band,
        remaining_seconds=int(summary.clock.remaining.total_seconds()),
    )
