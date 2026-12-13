"""How much of a case's allowed time is used.

TODO(Saad): stand-in for the SLA engine (M8). It uses the default turnaround times and knows
no public holidays. Once ``cases.deadline_at`` is filled in, that deadline is used instead.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import SlaCategory

# BR-37.
TURNAROUND_DAYS = {
    SlaCategory.CATEGORY_A: 3,
    SlaCategory.CATEGORY_B: 7,
    SlaCategory.MAJOR: 10,
}

# BR-5.
_AT_RISK_FROM = 0.75
_CRITICAL_FROM = 0.90

_SATURDAY = 5


class SlaBand(StrEnum):
    NORMAL = "normal"
    AT_RISK = "at_risk"
    CRITICAL = "critical"
    BREACHED = "breached"


@dataclass(frozen=True, slots=True)
class SlaClock:
    deadline: datetime
    remaining: timedelta
    """Working time until the deadline. Negative once it has passed."""
    band: SlaBand


def read_clock(
    category: SlaCategory, received_at: datetime, stored_deadline: datetime | None, now: datetime
) -> SlaClock:
    deadline = stored_deadline or deadline_for(category, received_at)
    if now >= deadline:
        return SlaClock(deadline, -working_time(deadline, now), SlaBand.BREACHED)
    remaining = working_time(now, deadline)
    allowed = working_time(received_at, deadline)
    share_used = 1 - remaining / allowed if allowed else 1.0
    if share_used >= _CRITICAL_FROM:
        band = SlaBand.CRITICAL
    elif share_used >= _AT_RISK_FROM:
        band = SlaBand.AT_RISK
    else:
        band = SlaBand.NORMAL
    return SlaClock(deadline, remaining, band)


def deadline_for(category: SlaCategory, received_at: datetime) -> datetime:
    """Return 23:59 on the N-th working day after the day of receipt (BR-38)."""
    day = received_at.astimezone(PAKISTAN_TIME).date()
    days_left = TURNAROUND_DAYS[category]
    while days_left:
        day += timedelta(days=1)
        days_left -= _is_working_day(day)
    return datetime.combine(day, time(23, 59), PAKISTAN_TIME)


def working_time(start: datetime, end: datetime) -> timedelta:
    """Add up the time between two moments that falls on working days (BR-38)."""
    total = timedelta()
    for day in _days(start, end):
        if _is_working_day(day):
            midnight = datetime.combine(day, time(), PAKISTAN_TIME)
            total += min(end, midnight + timedelta(days=1)) - max(start, midnight)
    return total


def _days(start: datetime, end: datetime) -> Iterator[date]:
    day = start.astimezone(PAKISTAN_TIME).date()
    last = end.astimezone(PAKISTAN_TIME).date()
    while day <= last:
        yield day
        day += timedelta(days=1)


def _is_working_day(day: date) -> bool:
    return day.weekday() < _SATURDAY
