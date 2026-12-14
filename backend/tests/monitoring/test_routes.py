from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from app.domain.enums import Rail
from app.monitoring.routes import Flight, Route, RouteHealth, read_health
from tests.factories import START

HBL = Route(Rail.ONELINK_IBFT, "HBL")


def _flight(sent: float, answer_after: float | None = 2, route: Route = HBL) -> Flight:
    sent_at = START + timedelta(seconds=sent)
    answered_at = None if answer_after is None else sent_at + timedelta(seconds=answer_after)
    return Flight(uuid4(), route, Decimal(1000), sent_at, answered_at)


def _health(flights: list[Flight], now: float) -> RouteHealth:
    return read_health(flights, START + timedelta(seconds=now))[HBL]


ANSWERED = [_flight(second) for second in range(0, 30, 3)]


def test_route_that_answers_is_not_silent() -> None:
    health = _health([*ANSWERED, _flight(33, None)], now=35)

    assert health.silent_since is None
    assert health.overdue == []
    assert health.usual == timedelta(seconds=2)


def test_several_unanswered_in_a_row_are_a_silence() -> None:
    lost = [_flight(second, None) for second in (30, 33, 36, 39, 42, 45)]

    # The fourth is overdue 12 seconds after it was sent.
    assert _health([*ANSWERED, *lost], now=50.9).silent_since is None
    health = _health([*ANSWERED, *lost], now=51)
    assert health.silent_since == lost[0].sent_at
    assert health.overdue == lost[:4]


def test_few_lost_payments_are_not_a_silence() -> None:
    lost = [_flight(second, None) for second in (30, 33, 36)]

    assert _health([*ANSWERED, *lost], now=300).silent_since is None


def test_lost_payments_between_answers_are_not_a_silence() -> None:
    mixed = [_flight(30 + second, None if second % 2 else 2) for second in range(30)]

    assert _health([*ANSWERED, *mixed], now=62).silent_since is None


def test_one_new_answer_ends_the_silence() -> None:
    lost = [_flight(second, None) for second in range(30, 60, 3)]
    assert _health([*ANSWERED, *lost], now=80).silent_since is not None

    assert _health([*ANSWERED, *lost, _flight(78)], now=81).silent_since is None


def test_answer_that_was_under_way_does_not_hide_a_silence() -> None:
    # Sent just before the bank went down, and answered after the first lost payment was sent.
    last = _flight(29, 4)
    lost = [_flight(second, None) for second in (30, 33, 36, 39)]

    assert _health([*ANSWERED, last, *lost], now=52).silent_since == lost[0].sent_at


def test_unknown_route_gets_a_full_minute() -> None:
    lost = [_flight(second, None) for second in range(4)]

    assert _health(lost, now=62).silent_since is None
    assert _health(lost, now=63).silent_since is not None


def test_slow_route_is_given_more_time() -> None:
    slow = [_flight(second, 10) for second in range(0, 60, 6)]

    assert _health(slow, now=80).limit == timedelta(seconds=40)


def test_routes_are_judged_apart() -> None:
    raast = Route(Rail.RAAST, "HBL")
    lost = [_flight(second, None) for second in range(30, 45, 3)]
    answered = [_flight(second, route=raast) for second in range(0, 45, 3)]

    health = read_health([*ANSWERED, *lost, *answered], START + timedelta(seconds=60))

    assert health[HBL].silent_since is not None
    assert health[raast].silent_since is None


def test_route_survives_being_written_down() -> None:
    assert Route.parse(str(HBL)) == HBL
