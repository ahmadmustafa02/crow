"""Registering complaints and opening cases for them."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.correlation.linking import NEEDS_LINK, find_payment, link_case
from app.correlation.rules import PAKISTAN_TIME, REPEAT_COMPLAINT_WINDOW
from app.correlation.scoring import same_account
from app.db.locks import lock_keys
from app.domain.enums import CaseStatus
from app.models import Case, Complaint, LinkCandidate
from app.schemas import ComplaintIn
from app.sla.deadlines import deadline_for

_ACTOR = "system:intake"


@dataclass(frozen=True, slots=True)
class Registered:
    complaint: Complaint
    case: Case
    is_new: bool
    """False when the intake system had already submitted this complaint."""


async def register(session: AsyncSession, complaint_in: ComplaintIn) -> Registered:
    """Store a complaint, open or join a case, and look for the payment it is about.

    Runs inside the caller's transaction. Resubmitting an ``external_id`` returns the
    stored complaint and changes nothing.
    """
    keys = {f"customer:{complaint_in.customer_reference}"}
    if complaint_in.external_id is not None:
        keys.add(f"complaint:{complaint_in.external_id}")
    await lock_keys(session, keys)

    if complaint_in.external_id is not None:
        submitted = await _find_submitted(session, complaint_in.external_id)
        if submitted is not None:
            return submitted

    complaint = Complaint(**complaint_in.model_dump())
    case = await _find_open_case(session, complaint)
    is_repeat = case is not None
    if case is None:
        case = Case(
            status=CaseStatus.NEW,
            sla_category=complaint_in.sla_category,
            received_at=complaint_in.received_at,
            deadline_at=deadline_for(complaint_in.sla_category, complaint_in.received_at),
        )
        session.add(case)
        await session.flush()
    # Complaints can arrive out of order, and the SLA runs from the earliest one.
    elif complaint_in.received_at < case.received_at:
        case.received_at = complaint_in.received_at
        case.deadline_at = deadline_for(case.sla_category, case.received_at)

    complaint.case_id = case.id
    session.add(complaint)
    await session.flush()
    await audit.write(
        session,
        actor=_ACTOR,
        action="complaint.attached" if is_repeat else "case.created",
        case_id=case.id,
        detail={
            "complaint_id": complaint.id,
            "channel": complaint.channel,
            "deadline_at": case.deadline_at,
        },
    )

    if case.status in NEEDS_LINK:
        await link_case(session, case)
    return Registered(complaint, case, is_new=True)


async def _find_submitted(session: AsyncSession, external_id: str) -> Registered | None:
    row = (
        await session.execute(
            select(Complaint, Case)
            .join(Case, Complaint.case_id == Case.id)
            .where(Complaint.external_id == external_id)
        )
    ).one_or_none()
    if row is None:
        return None
    complaint, case = row
    return Registered(complaint, case, is_new=False)


async def _find_open_case(session: AsyncSession, complaint: Complaint) -> Case | None:
    """Find the customer's open case about the same payment, if there is one.

    BR-19 compares customer, amount and date alone. Customers often send the same round
    amount to several people, and on those fields a second lost payment would disappear
    into the first one's case. So the payment each complaint points to decides first, and
    BR-19 applies only where that leaves the question open.
    """
    rows = (
        await session.execute(
            select(Case, Complaint)
            .join(Complaint, Complaint.case_id == Case.id)
            .where(
                Complaint.customer_reference == complaint.customer_reference,
                Case.status.not_in([CaseStatus.RESOLVED, CaseStatus.CLOSED]),
            )
            .order_by(Complaint.received_at.desc(), Complaint.id)
            .with_for_update(of=Case, key_share=True)
        )
    ).all()
    if not rows:
        return None

    decision = await find_payment(session, complaint)
    if decision.linked is not None:
        for case, _ in rows:
            if case.payment_id == decision.linked.payment.id:
                return case
    plausible = decision.payment_ids
    for case, earlier in rows:
        if _is_repeat(complaint, earlier):
            known = await _plausible_payments(session, case)
            if not plausible or not known or plausible & known:
                return case
    return None


async def _plausible_payments(session: AsyncSession, case: Case) -> set[UUID]:
    if case.payment_id is not None:
        return {case.payment_id}
    return set(
        await session.scalars(
            select(LinkCandidate.payment_id).where(LinkCandidate.case_id == case.id)
        )
    )


def _is_repeat(complaint: Complaint, earlier: Complaint) -> bool:
    """Whether two complaints of one customer describe the same payment (BR-19)."""
    if complaint.amount is None or complaint.amount != earlier.amount:
        return False
    if abs(_paid_on(complaint) - _paid_on(earlier)) > REPEAT_COMPLAINT_WINDOW:
        return False
    if (
        complaint.beneficiary_account is not None
        and earlier.beneficiary_account is not None
        and not same_account(complaint.beneficiary_account, earlier.beneficiary_account)
    ):
        return False
    return (
        complaint.reference is None
        or earlier.reference is None
        or complaint.reference == earlier.reference
    )


def _paid_on(complaint: Complaint) -> date:
    """The day of the payment, or the day of the complaint if the customer gave none."""
    if complaint.transaction_date is not None:
        return complaint.transaction_date
    return (complaint.transaction_at or complaint.received_at).astimezone(PAKISTAN_TIME).date()
