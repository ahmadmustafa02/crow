"""One payment that goes wrong on request, for showing Crow to people."""

import random
from datetime import datetime, timedelta
from decimal import Decimal
from secrets import randbelow

from app.domain.enums import DiagnosisLabel, EventType, Rail
from app.schemas import EventIn
from app.simulator.generate import Payment, Run

# Long enough ago that a 1LINK payment without an outcome is past its 30 minutes (BR-14).
_AGE = timedelta(minutes=45)
_SINCE_LAST_RECORD = timedelta(minutes=2)


def live_payment(
    *, amount: Decimal, bank: str, problem: DiagnosisLabel, now: datetime, seed: int | None = None
) -> tuple[list[EventIn], str]:
    """Make the records of a 1LINK payment that has already had ``problem`` by ``now``.

    Returns them with the ``source_event_id`` of the debit a customer would complain about.
    Nothing in them names the problem: Crow has to find it.
    """
    seed = randbelow(10**8 - 1) if seed is None else seed
    # Played once a day earlier, only to learn how long this payment takes.
    trial = now - timedelta(days=1)
    takes = max(event.occurred_at for event in _play(seed, amount, bank, problem, trial)) - trial
    paid_at = now - max(_AGE, takes + _SINCE_LAST_RECORD)
    events = _play(seed, amount, bank, problem, paid_at)
    debit = max(
        (event for event in events if event.event_type is EventType.DEBITED),
        key=lambda event: event.occurred_at,
    )
    return events, debit.source_event_id


def _play(
    seed: int, amount: Decimal, bank: str, problem: DiagnosisLabel, paid_at: datetime
) -> list[EventIn]:
    rng = random.Random(seed)  # noqa: S311  Nothing secret is made.
    run = Run(seed)
    payment = Payment(
        run=run,
        rng=rng,
        transaction_id=f"KP{seed:08d}",
        rail=Rail.ONELINK_IBFT,
        sender=f"03{rng.randrange(10**9):09d}",
        amount=amount,
        paid_at=paid_at.replace(microsecond=0),
        reference_number=seed,
    )
    payment.beneficiary(rng, bank)
    payment.play(problem)
    if problem is DiagnosisLabel.DUPLICATE:
        payment.again(f"KP{seed:08d}D", seed + 1).debit_only()
    return run.events()
