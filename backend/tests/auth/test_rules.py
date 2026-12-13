from datetime import UTC, datetime, timedelta

import pytest

from app.auth.rules import is_session_over, password_problem

START = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("password", "is_accepted"),
    [
        ("abcdefghij12", True),
        ("abcdefghi12", False),
        ("abcdefghijkl", False),
        ("123456789012", False),
    ],
)
def test_password_policy(password: str, is_accepted: bool) -> None:
    assert (password_problem(password) is None) is is_accepted


@pytest.mark.parametrize(
    ("last_active", "now", "is_over"),
    [
        (0, 29, False),
        (0, 30, True),
        (11 * 60 + 50, 12 * 60 - 1, False),
        (11 * 60 + 50, 12 * 60, True),
    ],
)
def test_session_limits(last_active: int, now: int, is_over: bool) -> None:
    assert (
        is_session_over(
            START, START + timedelta(minutes=last_active), START + timedelta(minutes=now)
        )
        is is_over
    )
