"""What went wrong, on which rails, and how long cases took (FR-M13).

Everything is counted from the records when asked, so the figures always agree with the
cases. A period covers the cases whose first complaint was received in it.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Subquery, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import ActionStatus, ApprovalDecision, DiagnosisLabel, Rail
from app.models import Approval, AuditEntry, Case, DraftedAction, Payment

# The audit log has every finding. A case that went to a person has no drafted reply, so
# counting the drafts' diagnoses would leave its finding out.
_FINDING = "diagnosis.recorded"


class CaseStage(StrEnum):
    """What a case can have reached, in order."""

    FINDING = "finding"
    DRAFT = "draft"
    """The first reply that passed the evidence check."""
    APPROVAL = "approval"
    """The last approval that the sent reply needed."""
    RESOLUTION = "resolution"


@dataclass(frozen=True, slots=True)
class FailureCount:
    label: DiagnosisLabel
    cases: int


@dataclass(frozen=True, slots=True)
class RailCount:
    rail: Rail
    cases: int
    payments: int
    stuck_payments: int


@dataclass(frozen=True, slots=True)
class StageTime:
    stage: CaseStage
    cases: int
    median_seconds: float | None
    p90_seconds: float | None


@dataclass(frozen=True, slots=True)
class CaseCounts:
    received: int
    linked: int
    diagnosed: int


async def count_cases(session: AsyncSession, since: datetime) -> CaseCounts:
    diagnosed = select(AuditEntry.case_id).where(AuditEntry.action == _FINDING)
    row = (
        await session.execute(
            select(
                func.count(),
                func.count(Case.payment_id),
                func.count().filter(Case.id.in_(diagnosed)),
            )
            .select_from(Case)
            .where(Case.received_at >= since)
        )
    ).one()
    return CaseCounts(*row)


async def count_failures(session: AsyncSession, since: datetime) -> list[FailureCount]:
    """Count the cases per label of their latest finding. One with two labels counts twice."""
    latest = (
        select(AuditEntry.detail)
        .join(Case, Case.id == AuditEntry.case_id)
        .where(AuditEntry.action == _FINDING, Case.received_at >= since)
        .ext(distinct_on(AuditEntry.case_id))
        .order_by(AuditEntry.case_id, AuditEntry.seq.desc())
        .subquery()
    )
    labels = select(
        func.jsonb_array_elements_text(latest.c.detail["labels"]).label("label")
    ).subquery()
    rows = await session.execute(select(labels.c.label, func.count()).group_by(labels.c.label))
    cases = {DiagnosisLabel(label): count for label, count in rows}
    return [FailureCount(label, cases.get(label, 0)) for label in DiagnosisLabel]


async def count_rails(session: AsyncSession, since: datetime) -> list[RailCount]:
    """Count complaint cases and payments per rail."""
    complained = await session.execute(
        select(Payment.rail, func.count())
        .join(Case, Case.payment_id == Payment.id)
        .where(Case.received_at >= since)
        .group_by(Payment.rail)
    )
    started = await session.execute(
        select(Payment.rail, func.count(), func.count().filter(Payment.is_stuck))
        .where(Payment.first_event_at >= since)
        .group_by(Payment.rail)
    )
    cases = dict(complained.tuples().all())
    payments = {rail: (count, stuck) for rail, count, stuck in started.tuples()}
    return [RailCount(rail, cases.get(rail, 0), *payments.get(rail, (0, 0))) for rail in Rail]


async def measure_stages(session: AsyncSession, since: datetime) -> list[StageTime]:
    """Measure how long cases took from the complaint to each stage (FR-M13.7).

    This is elapsed time, nights and weekends included, unlike the SLA clock.
    """
    return [await _measure(session, stage, reached, since) for stage, reached in _REACHED.items()]


# When each case reached a stage. Cases that have not are left out.
_REACHED: dict[CaseStage, Subquery] = {
    CaseStage.FINDING: (
        select(AuditEntry.case_id, func.min(AuditEntry.occurred_at))
        .where(AuditEntry.action == _FINDING)
        .group_by(AuditEntry.case_id)
        .subquery()
    ),
    CaseStage.DRAFT: (
        select(DraftedAction.case_id, func.min(DraftedAction.created_at))
        .group_by(DraftedAction.case_id)
        .subquery()
    ),
    CaseStage.APPROVAL: (
        select(DraftedAction.case_id, func.max(Approval.decided_at))
        .join(Approval, Approval.action_id == DraftedAction.id)
        .where(
            DraftedAction.status.in_([ActionStatus.APPROVED, ActionStatus.SENT]),
            Approval.decision == ApprovalDecision.APPROVE,
        )
        .group_by(DraftedAction.case_id)
        .subquery()
    ),
    CaseStage.RESOLUTION: (
        select(Case.id, Case.closed_at).where(Case.closed_at.is_not(None)).subquery()
    ),
}


async def _measure(
    session: AsyncSession, stage: CaseStage, reached: Subquery, since: datetime
) -> StageTime:
    case_id, reached_at = reached.c
    # A source's clock may run a little ahead of Crow's.
    seconds = func.greatest(func.extract("epoch", reached_at - Case.received_at), 0)
    row = (
        await session.execute(
            select(
                func.count(),
                func.percentile_cont(0.5).within_group(seconds),
                func.percentile_cont(0.9).within_group(seconds),
            )
            .select_from(Case)
            .join(reached, case_id == Case.id)
            .where(Case.received_at >= since)
        )
    ).one()
    return StageTime(stage, *row)
