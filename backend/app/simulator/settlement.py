"""A rail's settlement file for a day that Crow already knows, with a few things wrong in it.

It stands in for the file that 1LINK or Raast would send. Crow is not told what is wrong.
"""

import random
from collections.abc import Sequence
from dataclasses import replace
from decimal import Decimal

from app.domain.enums import PaymentState
from app.reconciliation.matching import OwnPayment
from app.reconciliation.settlement_file import FileLine

# With fewer payments than this, the mistakes would be most of the file.
FEWEST_PAYMENTS = 40

_LEFT_OUT = 3
_REPEATED = 2
_WRONG_AMOUNT = 2
_PAID_THOUGH_FAILED = 1
_PAID_WITHOUT_ANSWER = 2

# A zero too many, or a tenth too little.
_SLIPS = (Decimal(10), Decimal("0.9"))


def make_lines(payments: Sequence[OwnPayment], rng: random.Random) -> list[FileLine]:
    """Write a line for each payment that arrived, and make the mistakes."""
    of_the_day = [payment for payment in payments if payment.is_of_the_day]
    arrived = [payment for payment in of_the_day if payment.has_arrived]
    failed = [
        payment
        for payment in of_the_day
        if payment.state in (PaymentState.FAILED, PaymentState.REVERSED)
    ]
    unanswered = [payment for payment in of_the_day if not payment.state.is_terminal]

    picked = rng.sample(arrived, _LEFT_OUT + _REPEATED + _WRONG_AMOUNT)
    kept = [payment for payment in arrived if payment not in picked[:_LEFT_OUT]]
    repeated = picked[_LEFT_OUT : _LEFT_OUT + _REPEATED]
    wrong = {payment.id for payment in picked[_LEFT_OUT + _REPEATED :]}

    lines = [
        _slip(_line(payment), rng) if payment.id in wrong else _line(payment)
        for payment in [
            *kept,
            *repeated,
            *_some(failed, _PAID_THOUGH_FAILED, rng),
            *_some(unanswered, _PAID_WITHOUT_ANSWER, rng),
        ]
    ]
    lines.append(_from_another_company(rng.choice(lines), rng))
    return sorted(lines, key=lambda line: (line.sent_at, line.reference))


def _some(payments: list[OwnPayment], count: int, rng: random.Random) -> list[OwnPayment]:
    return rng.sample(payments, min(count, len(payments)))


def _line(payment: OwnPayment) -> FileLine:
    return FileLine(payment.reference or "", payment.sent_at, payment.bank, payment.amount)


def _slip(line: FileLine, rng: random.Random) -> FileLine:
    return replace(line, amount=(line.amount * rng.choice(_SLIPS)).quantize(Decimal("0.01")))


def _from_another_company(line: FileLine, rng: random.Random) -> FileLine:
    """A payment like this one, under a reference that we never gave."""
    return replace(line, reference=f"{line.reference[:-8]}9{rng.randrange(10**7):07d}")
