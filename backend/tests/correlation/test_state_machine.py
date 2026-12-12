from datetime import timedelta
from itertools import permutations

import pytest

from app.correlation.state_machine import outcome_due_at, replay
from app.domain.enums import EventType, PaymentState, Rail
from tests.factories import at, event

INITIATED = EventType.INITIATED
DEBITED = EventType.DEBITED
FORWARDED = EventType.FORWARDED
TIMED_OUT = EventType.TIMED_OUT
CREDITED = EventType.CREDITED
FAILED = EventType.FAILED
REVERSED = EventType.REVERSED


def _final(rail: Rail, *event_types: EventType) -> tuple[PaymentState, bool]:
    steps = replay(rail, [event(kind, minute) for minute, kind in enumerate(event_types)])
    return steps[-1].state, any(step.is_anomaly for step in steps)


@pytest.mark.parametrize(
    ("event_types", "state"),
    [
        ((INITIATED,), PaymentState.SENT),
        ((INITIATED, DEBITED), PaymentState.SENT),
        ((DEBITED, FORWARDED), PaymentState.IN_TRANSIT),
        ((DEBITED, FORWARDED, TIMED_OUT), PaymentState.IN_TRANSIT),
        ((DEBITED, FORWARDED, CREDITED), PaymentState.CREDITED),
        ((DEBITED, FORWARDED, TIMED_OUT, CREDITED), PaymentState.CREDITED),
        ((DEBITED, FORWARDED, FAILED), PaymentState.FAILED),
        ((DEBITED, FORWARDED, REVERSED), PaymentState.REVERSED),
        ((DEBITED, FORWARDED, FAILED, REVERSED), PaymentState.REVERSED),
        ((DEBITED, FORWARDED, CREDITED, CREDITED), PaymentState.CREDITED),
    ],
)
def test_valid_paths(event_types: tuple[EventType, ...], state: PaymentState) -> None:
    assert _final(Rail.ONELINK_IBFT, *event_types) == (state, False)


@pytest.mark.parametrize(
    ("event_types", "state"),
    [
        ((DEBITED, CREDITED), PaymentState.SENT),
        ((DEBITED, REVERSED), PaymentState.SENT),
        ((DEBITED, FORWARDED, CREDITED, REVERSED), PaymentState.CREDITED),
        ((DEBITED, FORWARDED, REVERSED, CREDITED), PaymentState.REVERSED),
        ((DEBITED, FORWARDED, FAILED, CREDITED), PaymentState.FAILED),
    ],
)
def test_forbidden_transition_is_an_anomaly_and_not_applied(
    event_types: tuple[EventType, ...], state: PaymentState
) -> None:
    assert _final(Rail.ONELINK_IBFT, *event_types) == (state, True)


@pytest.mark.parametrize("outcome", [CREDITED, FAILED, REVERSED])
def test_wallet_transfer_needs_no_switch_leg(outcome: EventType) -> None:
    state, is_anomaly = _final(Rail.WALLET, DEBITED, outcome)

    assert state.value == outcome.value
    assert not is_anomaly


def test_arrival_order_does_not_matter() -> None:
    events = [event(kind, minute) for minute, kind in enumerate((DEBITED, FORWARDED, FAILED))]
    events.append(event(REVERSED, 3))

    results = {
        tuple(step.state for step in replay(Rail.ONELINK_IBFT, order))
        for order in permutations(events)
    }

    assert results == {
        (PaymentState.SENT, PaymentState.IN_TRANSIT, PaymentState.FAILED, PaymentState.REVERSED)
    }


def test_simultaneous_events_follow_the_payment_lifecycle() -> None:
    steps = replay(Rail.ONELINK_IBFT, [event(CREDITED), event(FORWARDED), event(DEBITED)])

    assert [step.event.event_type for step in steps] == [DEBITED, FORWARDED, CREDITED]
    assert steps[-1].state is PaymentState.CREDITED


@pytest.mark.parametrize(
    ("rail", "minutes"), [(Rail.ONELINK_IBFT, 30), (Rail.RAAST, 10), (Rail.WALLET, 2)]
)
def test_stuck_clock_depends_on_the_rail(rail: Rail, minutes: int) -> None:
    events = [event(DEBITED, 0), event(FORWARDED, 1), event(TIMED_OUT, 2)]

    assert outcome_due_at(rail, events) == at(1) + timedelta(minutes=minutes)


def test_stuck_clock_starts_at_the_debit_without_a_switch_leg() -> None:
    assert outcome_due_at(Rail.ONELINK_IBFT, [event(INITIATED, 0), event(DEBITED, 1)]) == at(31)


def test_no_stuck_clock_before_money_moves() -> None:
    assert outcome_due_at(Rail.ONELINK_IBFT, [event(INITIATED)]) is None
