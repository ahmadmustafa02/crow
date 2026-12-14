"""Checking a settlement file, keeping the result and sending the approved claim."""

import hashlib
import logging
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.correlation.rules import PAKISTAN_TIME
from app.db.locks import lock_keys
from app.domain.enums import DifferenceKind, Rail
from app.models import Payment, Reconciliation, ReconciliationDifference
from app.reconciliation.claim import hash_claim, write_claim
from app.reconciliation.matching import OwnPayment, compare
from app.reconciliation.settlement_file import UnreadableFileError, read_file

logger = logging.getLogger(__name__)

_LOCK = "reconciliations"
_ONE_DAY = timedelta(days=1)


class ClaimRefusedError(Exception):
    """The approval was not recorded. The message is safe to show to the user."""


class CheckNotFoundError(ClaimRefusedError):
    pass


class ClaimDelivery(Protocol):
    async def deliver(self, check_id: UUID, rail: Rail, claim: str) -> None:
        """Send one claim. The receiver must ignore a repeat with the same ID."""
        ...


class MockClaimDelivery:
    """Sends nothing. Stands in until a rail's dispute desk is connected."""

    async def deliver(self, check_id: UUID, rail: Rail, claim: str) -> None:
        logger.info("claim %s would go out to %s", check_id, rail)


async def check_file(
    session: AsyncSession, *, file_name: str, content: str, user_id: UUID, now: datetime
) -> Reconciliation:
    """Compare a settlement file with our payments of its day, and keep what is off."""
    file = read_file(content)
    if file.day >= now.astimezone(PAKISTAN_TIME).date():
        raise UnreadableFileError("the day of this file is not over yet")
    await lock_keys(session, [_LOCK])
    own = await read_payments(session, file.rail, file.day)
    known = {payment.reference for payment in own}
    if not any(line.reference in known for line in file.lines):
        raise UnreadableFileError("none of the payments in this file are ours")

    result = compare(own, file.lines)
    claimed = await _claimed_before(session, file.rail, file.day)
    unclaimed = [one for one in result.differences if (one.kind, one.reference) not in claimed]
    check = Reconciliation(
        rail=file.rail,
        day=file.day,
        file_name=file_name,
        file_hash=hashlib.sha256(content.encode()).hexdigest(),
        payments=result.payments,
        agreed=result.agreed,
        amount=sum(one.amount for one in own if one.is_of_the_day and one.has_arrived),
        checked_by=user_id,
        checked_at=now,
        claim=write_claim(file.rail, file.day, result.agreed, unclaimed),
    )
    session.add(check)
    await session.flush()
    if check.claim is not None:
        check.claim_hash = hash_claim(check.id, check.claim)
    session.add_all(
        ReconciliationDifference(
            reconciliation_id=check.id,
            position=one.position,
            kind=one.kind,
            reference=one.reference,
            payment_id=one.payment_id,
            bank=one.bank,
            sent_at=one.sent_at,
            our_amount=one.our_amount,
            file_amount=one.file_amount,
            gap=one.gap,
            claimed_in=claimed.get((one.kind, one.reference)),
        )
        for one in result.differences
    )
    await session.flush()
    await audit.write(
        session,
        actor=f"user:{user_id}",
        action="reconciliation.checked",
        detail={
            "reconciliation_id": check.id,
            "rail": check.rail,
            "day": check.day.isoformat(),
            "file_hash": check.file_hash,
            "payments": check.payments,
            "differences": len(result.differences),
        },
    )
    return check


async def approve_claim(
    session: AsyncSession,
    check_id: UUID,
    *,
    user_id: UUID,
    claim_hash: str,
    delivery: ClaimDelivery,
) -> Reconciliation:
    """Send exactly the claim that was shown (BR-28)."""
    await lock_keys(session, [_LOCK])
    check = await session.get(Reconciliation, check_id, populate_existing=True)
    if check is None:
        raise CheckNotFoundError("check not found")
    if check.claim is None:
        raise ClaimRefusedError("there is nothing to claim")
    if check.claim_hash != claim_hash:
        raise ClaimRefusedError("the claim has changed since you read it")
    if check.claimed_at is not None:
        raise ClaimRefusedError("the claim is already sent")
    # A later check of the same day may have claimed the same payments.
    newer = await session.scalar(
        select(Reconciliation.id)
        .where(Reconciliation.rail == check.rail, Reconciliation.day == check.day)
        .where(Reconciliation.number > check.number)
        .limit(1)
    )
    if newer is not None:
        raise ClaimRefusedError("this day was checked again, so use the newer result")
    check.claimed_by, check.claimed_at = user_id, datetime.now(UTC)
    for difference in await read_differences(session, check_id):
        if difference.claimed_in is None and difference.kind.costs_money:
            difference.claimed_in = check.id
    await session.flush()
    await audit.write(
        session,
        actor=f"user:{user_id}",
        action="reconciliation.claim_approved",
        detail={"reconciliation_id": check.id, "rail": check.rail, "claim_hash": claim_hash},
    )
    await delivery.deliver(check.id, check.rail, check.claim)
    return check


async def read_differences(
    session: AsyncSession, check_id: UUID
) -> Sequence[ReconciliationDifference]:
    rows = await session.scalars(
        select(ReconciliationDifference)
        .where(ReconciliationDifference.reconciliation_id == check_id)
        .order_by(ReconciliationDifference.position)
    )
    return rows.all()


async def read_payments(session: AsyncSession, rail: Rail, day: date) -> list[OwnPayment]:
    """Return our payments of a day, and those of its neighbours that the file may mention."""
    starts = datetime.combine(day, time(), PAKISTAN_TIME)
    reference = Payment.rrn if rail is Rail.ONELINK_IBFT else Payment.end_to_end_id
    rows = await session.execute(
        select(
            Payment.id,
            reference,
            Payment.amount,
            Payment.beneficiary_institution,
            Payment.state,
            Payment.first_event_at,
        )
        .where(Payment.rail == rail)
        .where(Payment.first_event_at >= starts - _ONE_DAY)
        .where(Payment.first_event_at < starts + 2 * _ONE_DAY)
        .order_by(Payment.first_event_at, Payment.id)
    )
    return [
        OwnPayment(
            id=payment_id,
            reference=own_reference,
            amount=amount,
            bank=bank or "UNKNOWN",
            state=state,
            sent_at=sent_at,
            is_of_the_day=starts <= sent_at < starts + _ONE_DAY,
        )
        for payment_id, own_reference, amount, bank, state, sent_at in rows
    ]


async def _claimed_before(
    session: AsyncSession, rail: Rail, day: date
) -> dict[tuple[DifferenceKind, str], UUID]:
    """What earlier claims for this day already reported, so that nothing is claimed twice."""
    rows = await session.execute(
        select(
            ReconciliationDifference.kind,
            ReconciliationDifference.reference,
            ReconciliationDifference.claimed_in,
        )
        .join(Reconciliation, Reconciliation.id == ReconciliationDifference.reconciliation_id)
        .where(Reconciliation.rail == rail, Reconciliation.day == day)
    )
    return {(kind, reference): claimed_in for kind, reference, claimed_in in rows if claimed_in}
