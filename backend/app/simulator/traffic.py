"""A steady stream of payments, and banks that can be made to stop answering.

It stands in for the payment systems around Crow. It only ever hands over their records, and
no record says that a bank is down: Crow has to notice that the answers are missing.
"""

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from secrets import randbelow

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.correlation.ingest import ingest
from app.correlation.rules import STUCK_AFTER
from app.domain.enums import Rail
from app.monitoring.routes import Route
from app.schemas import EventIn
from app.simulator.generate import Payment, Run

# Every payment stays in the database and its audit log for good, so a forgotten demo must
# end by itself. It ends before the first unanswered payment counts as stuck (BR-14).
LONGEST_RUN = STUCK_AFTER[Rail.RAAST]

TICK_SECONDS = 0.5
_GAP_SECONDS = (0.45, 1.0)
_ANSWER_SECONDS = (1.0, 3.0)
_MAX_PER_TICK = 5
_RELEASED_PER_TICK = 4

_BANKS = {"HBL": 34, "UBL": 18, "MCB": 16, "MEEZAN": 18, "ALFALAH": 14}
_RAILS = {Rail.ONELINK_IBFT: 60, Rail.RAAST: 40}


@dataclass(slots=True)
class _Waiting:
    payment: Payment
    route: Route
    answer_at: datetime


class Traffic:
    def __init__(self, seed: int | None = None) -> None:
        self._seed = randbelow(10**8) if seed is None else seed
        self._rng = random.Random(self._seed)  # noqa: S311  Nothing secret is made.
        self._run = Run(self._seed)
        self._number = 0
        self._next_at: datetime | None = None
        self._waiting: list[_Waiting] = []
        # Kept until they are stored, so a failed write loses no record.
        self._unsent: list[EventIn] = []
        self.silenced: frozenset[Route] = frozenset()
        self.stops_at: datetime | None = None

    @property
    def is_running(self) -> bool:
        return self.stops_at is not None

    def start(self, now: datetime) -> None:
        if self.stops_at is None:
            self._next_at = now
            self.stops_at = now + LONGEST_RUN

    def stop(self) -> None:
        """Send nothing more. Every bank answers again, so that no payment is left open."""
        self.stops_at = None
        self.silenced = frozenset()

    def finish(self) -> None:
        """Stop, and let the next records answer every payment, also those just sent."""
        self.stop()
        for item in self._waiting:
            item.answer_at = item.payment.paid_at

    def silence(self, routes: frozenset[Route]) -> None:
        """Let exactly these routes give no answers."""
        self.silenced = routes

    def advance(self, now: datetime) -> list[EventIn]:
        """Return the records that the payment systems have produced by now."""
        if self.stops_at is not None and now >= self.stops_at:
            self.stop()
        self._answer(now)
        if self.stops_at is not None:
            self._send(now)
        self._unsent += self._run.events()
        self._run.records.clear()
        return self._unsent

    def stored(self) -> None:
        self._unsent = []

    def _send(self, now: datetime) -> None:
        next_at = self._next_at or now
        for _ in range(_MAX_PER_TICK):
            if next_at > now:
                break
            next_at += timedelta(seconds=self._rng.uniform(*_GAP_SECONDS))
            self._depart(now)
        # After a pause the stream goes on from now and does not catch up.
        self._next_at = max(next_at, now)

    def _depart(self, now: datetime) -> None:
        rail = self._rng.choices(list(_RAILS), list(_RAILS.values()))[0]
        bank = self._rng.choices(list(_BANKS), list(_BANKS.values()))[0]
        self._number += 1
        payment = Payment(
            run=self._run,
            rng=self._rng,
            transaction_id=f"LIVE{self._seed:08d}-{self._number:05d}",
            rail=rail,
            sender=f"03{self._rng.randrange(10**9):09d}",
            # Odd amounts, so that a vague complaint is not mistaken for one of these.
            amount=Decimal(self._rng.randrange(1_000, 95_000) // 10 * 10 + 7),
            paid_at=now,
            reference_number=self._number,
        )
        payment.beneficiary(self._rng, bank)
        payment.depart()
        answer_at = now + timedelta(seconds=self._rng.uniform(*_ANSWER_SECONDS))
        self._waiting.append(_Waiting(payment, Route(rail, bank), answer_at))

    def _answer(self, now: datetime) -> None:
        """Answer what is due. A bank that comes back works through its queue in order."""
        due = [
            item
            for item in self._waiting
            if item.answer_at <= now and item.route not in self.silenced
        ]
        overdue_from = now - timedelta(seconds=2 * TICK_SECONDS + 1)
        queued = [item for item in due if item.answer_at < overdue_from]
        held_back = queued[_RELEASED_PER_TICK:] if self.is_running else []
        for item in due:
            if item not in held_back:
                item.payment.arrive(now)
                self._waiting.remove(item)


async def drive(
    traffic: Traffic, sessionmaker: async_sessionmaker[AsyncSession], now: datetime
) -> None:
    """Hand what has happened by now to Crow, the way the adapters do."""
    events = traffic.advance(now)
    if not events:
        return
    async with sessionmaker.begin() as session:
        await ingest(session, events)
    traffic.stored()
