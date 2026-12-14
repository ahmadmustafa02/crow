"""Finding the payments on which a settlement file and our own records do not agree.

Fixed rules and exact references only. The language model has no part in this.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from app.domain.enums import DifferenceKind, PaymentState
from app.reconciliation.settlement_file import FileLine

NO_REFERENCE = "none"


@dataclass(frozen=True, slots=True)
class OwnPayment:
    id: UUID
    reference: str | None
    amount: Decimal
    bank: str
    state: PaymentState
    sent_at: datetime
    is_of_the_day: bool
    """Others are from the day before or after. The file may have them around midnight, but it
    does not have to."""

    @property
    def has_arrived(self) -> bool:
        return self.state is PaymentState.CREDITED


@dataclass(frozen=True, slots=True)
class Difference:
    position: int
    kind: DifferenceKind
    reference: str
    payment_id: UUID | None
    bank: str
    sent_at: datetime
    our_amount: Decimal | None
    file_amount: Decimal | None
    gap: Decimal


@dataclass(frozen=True, slots=True)
class Comparison:
    payments: int
    agreed: int
    differences: list[Difference]


@dataclass(frozen=True, slots=True)
class _Pair:
    """One payment as the two sides know it. At least one of them does."""

    own: OwnPayment | None
    line: FileLine | None
    is_repeat: bool = False

    @property
    def source(self) -> OwnPayment | FileLine:
        source = self.own or self.line
        assert source is not None  # noqa: S101
        return source


def compare(own: Iterable[OwnPayment], lines: Sequence[FileLine]) -> Comparison:
    pairs = sorted(
        _pair_up(own, lines),
        key=lambda pair: (
            pair.source.sent_at,
            pair.source.reference or NO_REFERENCE,
            pair.is_repeat,
        ),
    )
    differences = [
        _describe(position, pair, kind)
        for position, pair in enumerate(pairs)
        if (kind := _find_fault(pair)) is not None
    ]
    return Comparison(len(pairs), len(pairs) - len(differences), differences)


def _pair_up(own: Iterable[OwnPayment], lines: Sequence[FileLine]) -> list[_Pair]:
    expected: list[OwnPayment] = []
    unused: dict[str, list[OwnPayment]] = defaultdict(list)
    for payment in own:
        if payment.reference is not None:
            unused[payment.reference].append(payment)
        if payment.is_of_the_day and payment.has_arrived:
            expected.append(payment)

    pairs: list[_Pair] = []
    used: dict[str, OwnPayment] = {}
    for line in lines:
        candidates = unused[line.reference]
        if not candidates:
            repeated = used.get(line.reference)
            pairs.append(_Pair(repeated, line, is_repeat=repeated is not None))
            continue
        # References are used again in time, so prefer the payment that fits best.
        payment = min(
            candidates,
            key=lambda one: (one.amount != line.amount, abs(one.sent_at - line.sent_at)),
        )
        candidates.remove(payment)
        used[line.reference] = payment
        pairs.append(_Pair(payment, line))
    found = {pair.own.id for pair in pairs if pair.own}
    pairs += [_Pair(payment, None) for payment in expected if payment.id not in found]
    return pairs


def _find_fault(pair: _Pair) -> DifferenceKind | None:
    own, line = pair.own, pair.line
    if line is None:
        return DifferenceKind.MISSING
    if own is None:
        return DifferenceKind.UNKNOWN
    if pair.is_repeat:
        return DifferenceKind.PAID_TWICE
    if own.state in (PaymentState.FAILED, PaymentState.REVERSED):
        return DifferenceKind.REFUNDED
    if own.amount != line.amount:
        return DifferenceKind.WRONG_AMOUNT
    return None if own.has_arrived else DifferenceKind.FOUND


def _describe(position: int, pair: _Pair, kind: DifferenceKind) -> Difference:
    own, line, source = pair.own, pair.line, pair.source
    match kind:
        case DifferenceKind.FOUND:
            gap = Decimal(0)
        case DifferenceKind.WRONG_AMOUNT if own and line:
            gap = abs(own.amount - line.amount)
        case _:
            gap = line.amount if line else source.amount
    return Difference(
        position=position,
        kind=kind,
        reference=source.reference or NO_REFERENCE,
        payment_id=own.id if own else None,
        bank=source.bank,
        sent_at=source.sent_at,
        our_amount=own.amount if own else None,
        file_amount=line.amount if line else None,
        gap=gap,
    )
