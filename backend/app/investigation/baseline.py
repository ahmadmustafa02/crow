"""The rule baseline that the investigator agent is measured against (BR-56).

It assigns one label from the payment timeline alone. It reads no complaint text and
calls no model, so whatever the agent adds over simple rules shows up as a difference.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.correlation.state_machine import in_order, outcome_due_at
from app.domain.enums import DiagnosisLabel, EventType
from app.models import Event, Payment


@dataclass(frozen=True, slots=True)
class Baseline:
    label: DiagnosisLabel | None
    """``None`` while the payment is still within its normal processing time."""
    event_ids: tuple[UUID, ...] = ()
    """The events the label rests on."""


def classify(payment: Payment, events: Sequence[Event], now: datetime) -> Baseline:
    """Label a payment by the first rule that matches."""
    ordered = in_order(events)

    def find(event_type: EventType) -> list[Event]:
        return [event for event in ordered if event.event_type is event_type]

    if payment.is_duplicate:
        return _baseline(DiagnosisLabel.DUPLICATE, find(EventType.DEBITED))
    if reversals := find(EventType.REVERSED):
        return _baseline(DiagnosisLabel.REVERSED, reversals[:1])

    due_at = outcome_due_at(payment.rail, ordered)
    if credits := find(EventType.CREDITED):
        is_late = due_at is not None and credits[0].occurred_at > due_at
        label = DiagnosisLabel.CREDITED_LATE if is_late else DiagnosisLabel.NO_FAULT
        return _baseline(label, credits[:1])

    if failures := find(EventType.FAILED):
        return _baseline(DiagnosisLabel.STUCK, failures[:1])
    if due_at is not None and now >= due_at:
        return _baseline(DiagnosisLabel.STUCK, ordered[-1:])
    return Baseline(label=None)


def _baseline(label: DiagnosisLabel, events: Sequence[Event]) -> Baseline:
    return Baseline(label, tuple(event.id for event in events))
