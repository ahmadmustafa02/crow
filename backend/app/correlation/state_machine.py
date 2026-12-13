"""The payment state machine (BR-16).

A payment's state is always recomputed from all of its events rather than advanced by
the latest arrival. Events arrive out of order, and replaying them by source time gives
the same answer whatever the arrival order was.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from app.correlation.rules import STUCK_AFTER
from app.domain.enums import EventType, PaymentState, Rail
from app.models import Event

_REPORTED_STATE = {
    EventType.INITIATED: PaymentState.SENT,
    EventType.DEBITED: PaymentState.SENT,
    EventType.FORWARDED: PaymentState.IN_TRANSIT,
    EventType.TIMED_OUT: PaymentState.IN_TRANSIT,
    EventType.CREDITED: PaymentState.CREDITED,
    EventType.FAILED: PaymentState.FAILED,
    EventType.REVERSED: PaymentState.REVERSED,
}

_TRANSITIONS = {
    (PaymentState.SENT, PaymentState.IN_TRANSIT),
    (PaymentState.IN_TRANSIT, PaymentState.CREDITED),
    (PaymentState.IN_TRANSIT, PaymentState.FAILED),
    (PaymentState.IN_TRANSIT, PaymentState.REVERSED),
    (PaymentState.FAILED, PaymentState.REVERSED),
}

# A wallet transfer has no switch leg, so its outcome follows directly from SENT. BR-16
# names only the credit; failures and reversals need the same path to be representable.
_WALLET_TRANSITIONS = _TRANSITIONS | {
    (PaymentState.SENT, PaymentState.CREDITED),
    (PaymentState.SENT, PaymentState.FAILED),
    (PaymentState.SENT, PaymentState.REVERSED),
}

_SWITCH_LEG = frozenset({EventType.FORWARDED, EventType.TIMED_OUT})

# Orders events that share a timestamp by their place in a payment's life.
_LIFECYCLE_ORDER = {
    event_type: position
    for position, event_type in enumerate(
        (
            EventType.INITIATED,
            EventType.DEBITED,
            EventType.FORWARDED,
            EventType.TIMED_OUT,
            EventType.FAILED,
            EventType.CREDITED,
            EventType.REVERSED,
        )
    )
}


@dataclass(frozen=True, slots=True)
class Step:
    event: Event
    state: PaymentState
    """The payment's state after this event."""
    is_anomaly: bool
    """The event reported an outcome the payment could not move to, so it was not applied."""


def in_order(events: Iterable[Event]) -> list[Event]:
    return sorted(
        events,
        key=lambda event: (
            event.occurred_at,
            _LIFECYCLE_ORDER[event.event_type],
            event.source_system,
            event.source_event_id,
        ),
    )


def replay(rail: Rail, events: Iterable[Event]) -> list[Step]:
    """Run the events through the state machine in source-time order."""
    transitions = _WALLET_TRANSITIONS if rail is Rail.WALLET else _TRANSITIONS
    state = PaymentState.SENT
    steps = []
    for event in in_order(events):
        reported = _REPORTED_STATE[event.event_type]
        is_anomaly = False
        if (state, reported) in transitions:
            state = reported
        elif reported.is_terminal and reported is not state:
            is_anomaly = True
        # Otherwise the event confirms or predates the current state: several sources
        # report the same step, and their clocks differ slightly.
        steps.append(Step(event, state, is_anomaly))
    return steps


def outcome_due_at(rail: Rail, events: Sequence[Event]) -> datetime | None:
    """When the payment counts as stuck if it still has no outcome (BR-14).

    The clock starts at the first switch-leg event. A payment that was debited but never
    reached the switch has none, so its clock starts at the debit: the customer's money
    has left either way. Before any money moves there is nothing to be stuck.
    """
    ordered = in_order(events)
    start = next(
        (event.occurred_at for event in ordered if event.event_type in _SWITCH_LEG), None
    ) or next(
        (event.occurred_at for event in ordered if event.event_type is EventType.DEBITED), None
    )
    return start + STUCK_AFTER[rail] if start else None
