from collections.abc import Iterator
from datetime import datetime, timedelta

from app.domain.enums import EventType, Rail
from app.monitoring.routes import Route
from app.schemas import EventIn
from app.simulator.traffic import LONGEST_RUN, Traffic
from tests.factories import START

HBL = Route(Rail.ONELINK_IBFT, "HBL")


def _play(traffic: Traffic, start: datetime, seconds: float) -> Iterator[EventIn]:
    for tick in range(int(seconds * 2)):
        yield from traffic.advance(start + timedelta(seconds=tick / 2))
        traffic.stored()


def _answered(events: list[EventIn]) -> int:
    return sum(event.event_type is EventType.CREDITED for event in events)


def _sent(events: list[EventIn]) -> int:
    return sum(event.event_type is EventType.FORWARDED for event in events)


def test_nothing_happens_before_the_start() -> None:
    assert list(_play(Traffic(seed=1), START, 10)) == []


def test_payments_are_sent_and_answered() -> None:
    traffic = Traffic(seed=1)
    traffic.start(START)

    events = list(_play(traffic, START, 60))

    assert 70 <= _sent(events) <= 110
    assert _sent(events) - _answered(events) <= 8
    assert len({event.source_event_id for event in events}) == len(events)


def test_silent_route_gives_no_answers_and_nothing_says_why() -> None:
    traffic = Traffic(seed=1)
    traffic.start(START)
    traffic.silence(frozenset({HBL}))

    events = list(_play(traffic, START, 60))
    of_route = [
        event
        for event in events
        if event.rail is HBL.rail and event.beneficiary_institution == HBL.bank
    ]

    assert {event.event_type for event in of_route} == {EventType.DEBITED, EventType.FORWARDED}
    assert _answered(events) > 0


def test_every_waiting_payment_is_answered_when_the_bank_comes_back() -> None:
    traffic = Traffic(seed=1)
    traffic.start(START)
    traffic.silence(frozenset({HBL}))
    before = list(_play(traffic, START, 60))
    traffic.silence(frozenset())
    traffic.stop()

    after = list(_play(traffic, START + timedelta(seconds=60), 5))

    assert _sent(after) == 0
    assert _answered(before) + _answered(after) == _sent(before)


def test_it_stops_by_itself_and_leaves_nothing_open() -> None:
    traffic = Traffic(seed=1)
    traffic.start(START)
    traffic.silence(frozenset({HBL}))

    events = list(_play(traffic, START, LONGEST_RUN.total_seconds() + 5))

    assert not traffic.is_running
    assert _answered(events) == _sent(events)


def test_records_are_handed_over_again_until_they_are_stored() -> None:
    traffic = Traffic(seed=1)
    traffic.start(START)

    first = list(traffic.advance(START))
    second = list(traffic.advance(START + timedelta(seconds=5)))

    assert first
    assert second[: len(first)] == first


def test_finishing_answers_even_what_was_just_sent() -> None:
    traffic = Traffic(seed=1)
    traffic.start(START)
    before = list(_play(traffic, START, 10))
    traffic.finish()

    after = traffic.advance(START + timedelta(seconds=10))

    assert _answered(before) + _answered(after) == _sent(before)
