from datetime import datetime, timedelta

import pytest

from app.board.deadlines import SlaBand, deadline_for, read_clock, working_time
from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import SlaCategory

A, B = SlaCategory.CATEGORY_A, SlaCategory.CATEGORY_B


def _at(day: int, hour: int = 0, minute: int = 0) -> datetime:
    """A moment in October 2026, Pakistan time. The 19th is a Monday."""
    return datetime(2026, 10, day, hour, minute, tzinfo=PAKISTAN_TIME)


@pytest.mark.parametrize(
    ("category", "received", "deadline"),
    [
        # The case in the specification's screens.
        (B, _at(20, 11, 15), _at(29, 23, 59)),
        (A, _at(19, 0, 0), _at(22, 23, 59)),
        (A, _at(22, 23, 59), _at(27, 23, 59)),
        # Received on a Saturday: Monday is the first working day.
        (A, _at(24, 12, 0), _at(28, 23, 59)),
    ],
)
def test_deadline(category: SlaCategory, received: datetime, deadline: datetime) -> None:
    assert deadline_for(category, received) == deadline


def test_weekends_are_not_working_time() -> None:
    friday_noon, monday_noon = _at(23, 12), _at(26, 12)

    assert working_time(friday_noon, monday_noon) == timedelta(days=1)
    assert working_time(_at(24, 1), _at(25, 23)) == timedelta()


def test_remaining_time_matches_the_screens() -> None:
    clock = read_clock(B, _at(20, 11, 15), None, _at(29, 14, 0))

    assert clock.remaining == timedelta(hours=9, minutes=59)
    assert clock.band is SlaBand.CRITICAL


@pytest.mark.parametrize(
    ("used", "band"),
    [
        (74, SlaBand.NORMAL),
        (75, SlaBand.AT_RISK),
        (89, SlaBand.AT_RISK),
        (90, SlaBand.CRITICAL),
        (99, SlaBand.CRITICAL),
        (100, SlaBand.BREACHED),
    ],
)
def test_bands(used: int, band: SlaBand) -> None:
    start = _at(19)
    clock = read_clock(A, start, start + timedelta(minutes=100), start + timedelta(minutes=used))

    assert clock.band is band


def test_breached_case_counts_up() -> None:
    clock = read_clock(A, _at(19), _at(20), _at(20, 3))

    assert clock.remaining == timedelta(hours=-3)
