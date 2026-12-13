"""Linking cases to the payments their complaints are about."""

from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import audit
from app.correlation.link_scoring import LinkDecision, decide, match
from app.correlation.rules import LINK_LOOKBACK, LINK_RETRY_PERIOD
from app.domain.enums import CaseStatus
from app.models import Case, Complaint, LinkCandidate, Payment

_ACTOR = "system:linking"

# A longer list would not help a reviewer choose.
_MAX_CANDIDATES = 10

NEEDS_LINK = frozenset({CaseStatus.NEW, CaseStatus.UNLINKED, CaseStatus.AWAITING_LINK_REVIEW})
"""Statuses in which a case is still looking for its payment."""

_ACTIONS = {
    CaseStatus.INVESTIGATING: "case.linked",
    CaseStatus.AWAITING_LINK_REVIEW: "case.link_review_requested",
    CaseStatus.UNLINKED: "case.unlinked",
}


async def find_payment(session: AsyncSession, complaint: Complaint) -> LinkDecision:
    """Decide which payment one complaint is about. Changes nothing."""
    payments = await _find_payments(session, complaint)
    return decide(match(complaint, payment) for payment in payments)


async def link_case(session: AsyncSession, case: Case) -> None:
    """Look for the case's payment and record the result on the case.

    Each complaint is judged separately and the most certain answer wins, so a vague
    repeat complaint never weakens what an earlier one established.
    """
    complaints = await session.scalars(
        select(Complaint).where(Complaint.case_id == case.id).order_by(Complaint.received_at)
    )
    decisions = [await find_payment(session, complaint) for complaint in complaints]
    decision = max(decisions, key=_certainty)

    previous_status = case.status
    case.status = decision.status
    if decision.linked is not None:
        case.payment_id = decision.linked.payment.id
        case.link_score = decision.linked.score
    candidates = decision.candidates[:_MAX_CANDIDATES]
    await session.execute(delete(LinkCandidate).where(LinkCandidate.case_id == case.id))
    session.add_all(
        LinkCandidate(
            case_id=case.id,
            payment_id=candidate.payment.id,
            score=candidate.score,
            signals=sorted(signal.value for signal in candidate.signals),
        )
        for candidate in candidates
    )
    await session.flush()

    if case.status is not previous_status:
        await audit.write(
            session,
            actor=_ACTOR,
            action=_ACTIONS[case.status],
            case_id=case.id,
            detail={
                "payment_id": case.payment_id,
                "candidates": [
                    {
                        "payment_id": candidate.payment.id,
                        "score": candidate.score,
                        "signals": sorted(candidate.signals),
                    }
                    for candidate in candidates
                ],
            },
        )


async def retry_links(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Look again for the payments of recent cases that have none.

    A complaint can arrive before its payment's events do, for example when a source is
    down or delivers in batches. A case in review is retried too: similar payments may
    have sent it there before the right one arrived.
    """
    is_waiting = and_(
        Case.status.in_(NEEDS_LINK),
        Case.created_at >= datetime.now(UTC) - LINK_RETRY_PERIOD,
    )
    async with sessionmaker() as session:
        case_ids = list(await session.scalars(select(Case.id).where(is_waiting)))
    for case_id in case_ids:
        async with sessionmaker.begin() as session:
            await _retry(session, case_id, is_waiting)


async def _retry(session: AsyncSession, case_id: UUID, is_waiting: ColumnElement[bool]) -> None:
    case = await session.scalar(
        select(Case)
        .where(Case.id == case_id, is_waiting)
        .with_for_update(skip_locked=True, key_share=True)
    )
    if case is not None:
        await link_case(session, case)


async def _find_payments(session: AsyncSession, complaint: Complaint) -> Iterable[Payment]:
    """Load every payment that could be a plausible match, and few others.

    Day and institution alone cannot reach the review threshold, so a match always
    agrees on the amount, an account or the reference.
    """
    conditions: list[ColumnElement[bool]] = []
    if complaint.amount is not None:
        conditions.append(Payment.amount == complaint.amount)
    for given, recorded in (
        (complaint.sender_account, Payment.sender_account),
        (complaint.beneficiary_account, Payment.beneficiary_account),
    ):
        if given is not None:
            conditions += [recorded.endswith(given), literal(given).endswith(recorded)]
    if complaint.reference is not None:
        conditions += [
            Payment.rrn == complaint.reference,
            Payment.end_to_end_id == complaint.reference,
        ]
    if not conditions:
        return []
    return await session.scalars(
        select(Payment).where(
            Payment.first_event_at >= complaint.received_at - LINK_LOOKBACK,
            Payment.first_event_at <= complaint.received_at,
            or_(*conditions),
        )
    )


def _certainty(decision: LinkDecision) -> tuple[bool, Decimal]:
    best = decision.linked or next(iter(decision.candidates), None)
    return decision.linked is not None, best.score if best else Decimal(0)
