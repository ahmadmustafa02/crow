"""Cases as one line each, for the deadline board and the case header."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.board.deadlines import SlaClock, read_clock
from app.domain.enums import CaseStatus
from app.models import Case, Complaint, DraftedAction, Payment

FINISHED = frozenset({CaseStatus.RESOLVED, CaseStatus.CLOSED})

# The order depends on working time, so it is worked out here and not by the database. These
# bound how many cases that loads.
MAX_OPEN = 500
MAX_FINISHED = 50


@dataclass(frozen=True, slots=True)
class CaseSummary:
    case: Case
    complaint: Complaint
    """The latest one."""
    payment: Payment | None
    draft: DraftedAction | None
    """The latest one."""
    clock: SlaClock

    @property
    def amount(self) -> Decimal | None:
        return self.payment.amount if self.payment else self.complaint.amount


async def open_cases(session: AsyncSession) -> list[CaseSummary]:
    """Return the open cases, most urgent first (BR-6)."""
    cases = await session.scalars(
        select(Case)
        .where(Case.status.not_in(FINISHED))
        .order_by(Case.received_at, Case.number)
        .limit(MAX_OPEN)
    )
    return sorted(await summarise(session, cases.all()), key=_urgency)


async def finished_cases(session: AsyncSession) -> list[CaseSummary]:
    """Return the latest finished cases, newest first."""
    cases = await session.scalars(
        select(Case)
        .where(Case.status.in_(FINISHED))
        .order_by(Case.closed_at.desc().nulls_last(), Case.number.desc())
        .limit(MAX_FINISHED)
    )
    return await summarise(session, cases.all())


async def summarise(session: AsyncSession, cases: Sequence[Case]) -> list[CaseSummary]:
    """Look up what belongs to each case, keeping their order."""
    case_ids = [case.id for case in cases]
    complaints = await session.scalars(
        select(Complaint)
        .where(Complaint.case_id.in_(case_ids))
        .ext(distinct_on(Complaint.case_id))
        .order_by(Complaint.case_id, Complaint.received_at.desc(), Complaint.id)
    )
    drafts = await session.scalars(
        select(DraftedAction)
        .where(DraftedAction.case_id.in_(case_ids))
        .ext(distinct_on(DraftedAction.case_id))
        .order_by(DraftedAction.case_id, DraftedAction.created_at.desc(), DraftedAction.id)
    )
    payments = await session.scalars(
        select(Payment).where(Payment.id.in_([case.payment_id for case in cases]))
    )
    complaint_of = {item.case_id: item for item in complaints}
    draft_of = {item.case_id: item for item in drafts}
    payment_of = {item.id: item for item in payments}
    now = datetime.now(UTC)
    return [
        CaseSummary(
            case=case,
            complaint=complaint_of[case.id],
            payment=payment_of.get(case.payment_id) if case.payment_id else None,
            draft=draft_of.get(case.id),
            # A finished case keeps the clock it was closed with.
            clock=read_clock(
                case.sla_category, case.received_at, case.deadline_at, case.closed_at or now
            ),
        )
        for case in cases
    ]


def _urgency(summary: CaseSummary) -> tuple[float, Decimal, datetime]:
    # Breached cases come first because their remaining time is negative.
    return (
        summary.clock.remaining.total_seconds(),
        -(summary.amount or Decimal(0)),
        summary.case.received_at,
    )
