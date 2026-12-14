"""Deciding whether a route has gone silent.

A route is one rail to one bank. A payment that gets no answer is a problem for one customer.
Several in a row, with no other answer in between, is a problem with the route. This says so
long before a single payment counts as stuck (BR-14), and before most customers notice.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from statistics import median
from typing import NamedTuple
from uuid import UUID

from app.domain.enums import Rail

# One lost payment is not an outage, and neither are two customers with bad luck.
MIN_UNANSWERED = 4

# A payment is overdue after this many times the route's usual answer time, within limits: a
# very fast route must not raise an alarm over a short pause, and a slow one must not hide one.
_TIMES_USUAL = 4
_SHORTEST_LIMIT = timedelta(seconds=12)
LONGEST_LIMIT = timedelta(seconds=60)

# With fewer answers than this nobody knows what is usual, so the longest limit applies.
_MIN_ANSWERS = 5
_RECENT_ANSWERS = 30


class Route(NamedTuple):
    rail: Rail
    bank: str

    def __str__(self) -> str:
        return f"{self.rail}:{self.bank}"

    @classmethod
    def parse(cls, text: str) -> "Route":
        rail, _, bank = text.partition(":")
        return cls(Rail(rail), bank)


@dataclass(frozen=True, slots=True)
class Flight:
    """One payment on its way to another bank."""

    payment_id: UUID
    route: Route
    amount: Decimal
    sent_at: datetime
    answered_at: datetime | None


@dataclass(frozen=True, slots=True)
class RouteHealth:
    route: Route
    flights: Sequence[Flight]
    """In the order they were sent."""
    usual: timedelta | None
    """How long an answer usually takes, if enough are known."""
    limit: timedelta
    """After this long without an answer a payment is overdue."""
    overdue: Sequence[Flight]
    last_answer_at: datetime | None
    silent_since: datetime | None
    """When the first payment of the silence was sent. ``None`` while the route answers."""


def read_health(flights: Iterable[Flight], now: datetime) -> dict[Route, RouteHealth]:
    """Work out how every route is doing from its latest payments."""
    by_route: defaultdict[Route, list[Flight]] = defaultdict(list)
    for flight in flights:
        by_route[flight.route].append(flight)
    return {route: _read_route(route, members, now) for route, members in by_route.items()}


def _read_route(route: Route, flights: list[Flight], now: datetime) -> RouteHealth:
    flights.sort(key=lambda flight: flight.sent_at)
    answers = [
        (flight.answered_at - flight.sent_at).total_seconds()
        for flight in flights
        if flight.answered_at is not None
    ][-_RECENT_ANSWERS:]
    usual = timedelta(seconds=median(answers)) if len(answers) >= _MIN_ANSWERS else None
    limit = (
        min(max(_TIMES_USUAL * usual, _SHORTEST_LIMIT), LONGEST_LIMIT) if usual else LONGEST_LIMIT
    )
    last_answer_at = max(
        (flight.answered_at for flight in flights if flight.answered_at is not None), default=None
    )
    due = [flight for flight in flights if flight.sent_at <= now - limit]
    unanswered_in_a_row = 0
    for flight in reversed(due):
        if flight.answered_at is not None:
            break
        unanswered_in_a_row += 1
    # An answer to any payment, also to a newer one, shows that the route works.
    has_recent_answer = last_answer_at is not None and last_answer_at > now - limit
    is_silent = unanswered_in_a_row >= MIN_UNANSWERED and not has_recent_answer
    return RouteHealth(
        route=route,
        flights=flights,
        usual=usual,
        limit=limit,
        overdue=[flight for flight in due if flight.answered_at is None],
        last_answer_at=last_answer_at,
        silent_since=due[-unanswered_in_a_row].sent_at if is_silent else None,
    )
