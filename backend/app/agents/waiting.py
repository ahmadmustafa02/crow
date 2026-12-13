"""Deciding whether it is too early to investigate a payment."""

from datetime import datetime

from app.correlation.rules import STUCK_AFTER
from app.models import Payment


def is_processing(payment: Payment, now: datetime) -> bool:
    """Whether the payment may still complete normally, so nothing can be concluded yet.

    This always ends: the payment gets an outcome, or it becomes overdue (BR-14). One that
    never moved any money has no due time, so it gets the same period from its first event.
    """
    if payment.state.is_terminal or payment.is_duplicate:
        return False
    due_at = payment.outcome_due_at or payment.first_event_at + STUCK_AFTER[payment.rail]
    return now < due_at
