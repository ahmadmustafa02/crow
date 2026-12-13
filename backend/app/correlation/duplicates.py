"""Detecting one transfer that was charged more than once (BR-15)."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise
from uuid import UUID

from app.correlation.rules import DUPLICATE_WINDOW
from app.domain.enums import EventType, PaymentState, SourceSystem
from app.models import Event


@dataclass(frozen=True, slots=True)
class Movements:
    """The debits and credits of one payment, with repeated reports collapsed."""

    payment_id: UUID
    debits: tuple[datetime, ...]
    credits: int
    is_reversed: bool


def movements_of(payment_id: UUID, state: PaymentState, events: Iterable[Event]) -> Movements:
    """Count money movements, not reports of them.

    The wallet ledger and the switch may both report the same debit. The source that
    reported the most debits therefore gives the true number.
    """
    debits: defaultdict[SourceSystem, list[datetime]] = defaultdict(list)
    credits: Counter[SourceSystem] = Counter()
    for event in events:
        if event.event_type is EventType.DEBITED:
            debits[event.source_system].append(event.occurred_at)
        elif event.event_type is EventType.CREDITED:
            credits[event.source_system] += 1
    most_debits: list[datetime] = max(debits.values(), key=len, default=[])
    return Movements(
        payment_id=payment_id,
        debits=tuple(sorted(most_debits)),
        credits=max(credits.values(), default=0),
        is_reversed=state is PaymentState.REVERSED,
    )


def is_duplicate(payment: Movements, others: Sequence[Movements]) -> bool:
    """Decide whether ``payment`` belongs to a duplicate charge.

    ``others`` are payments with the same sender, amount and beneficiary. Reversed
    payments are left out: the customer has that money back, and paying again after a
    reversal is an ordinary retry.
    """
    if payment.is_reversed or not payment.debits:
        return False
    group = [payment] + [
        other for other in others if not other.is_reversed and _are_close(payment, other)
    ]
    if len(group) == 1 and not _has_close_pair(payment.debits):
        return False
    debits = sum(len(member.debits) for member in group)
    credits = sum(member.credits for member in group)
    return debits > 1 and credits <= 1


def _are_close(left: Movements, right: Movements) -> bool:
    return any(
        abs(first - second) <= DUPLICATE_WINDOW for first in left.debits for second in right.debits
    )


def _has_close_pair(ordered: Sequence[datetime]) -> bool:
    return any(later - earlier <= DUPLICATE_WINDOW for earlier, later in pairwise(ordered))
