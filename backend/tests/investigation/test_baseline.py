from datetime import datetime
from uuid import uuid4

import pytest

from app.domain.enums import DiagnosisLabel, EventType
from app.investigation.baseline import classify
from app.models import Event
from tests.factories import at, event, payment

DEBITED = EventType.DEBITED
FORWARDED = EventType.FORWARDED
CREDITED = EventType.CREDITED
FAILED = EventType.FAILED
REVERSED = EventType.REVERSED

DUE_AT = 31
"""Every timeline below is forwarded at minute 1, so it is due 30 minutes later."""
LONG_AFTER = at(600)

Timeline = list[tuple[EventType, float]]


def _events(timeline: Timeline) -> list[Event]:
    events = [event(kind, minutes) for kind, minutes in timeline]
    for item in events:
        item.id = uuid4()
    return events


@pytest.mark.parametrize(
    ("outcome", "now", "label"),
    [
        pytest.param([(CREDITED, 2)], LONG_AFTER, DiagnosisLabel.NO_FAULT, id="on time"),
        pytest.param([(CREDITED, DUE_AT)], LONG_AFTER, DiagnosisLabel.NO_FAULT, id="just in time"),
        pytest.param(
            [(CREDITED, DUE_AT + 0.1)], LONG_AFTER, DiagnosisLabel.CREDITED_LATE, id="late"
        ),
        pytest.param(
            [(FAILED, 2), (REVERSED, 9)], LONG_AFTER, DiagnosisLabel.REVERSED, id="reversed"
        ),
        pytest.param([(FAILED, 2)], at(3), DiagnosisLabel.STUCK, id="failed, money not returned"),
        pytest.param([], at(DUE_AT), DiagnosisLabel.STUCK, id="no outcome"),
        pytest.param([], at(DUE_AT - 0.1), None, id="still processing"),
    ],
)
def test_label_follows_the_timeline(
    outcome: Timeline, now: datetime, label: DiagnosisLabel | None
) -> None:
    events = _events([(DEBITED, 0), (FORWARDED, 1), *outcome])

    assert classify(payment(), events, now).label is label


def test_duplicate_takes_precedence() -> None:
    events = _events([(DEBITED, 0), (FORWARDED, 1), (REVERSED, 5)])

    assert classify(payment(is_duplicate=True), events, LONG_AFTER).label is (
        DiagnosisLabel.DUPLICATE
    )


def test_label_cites_the_deciding_event() -> None:
    events = _events([(DEBITED, 0), (FORWARDED, 1), (CREDITED, 90)])

    assert classify(payment(), events, LONG_AFTER).event_ids == (events[2].id,)
