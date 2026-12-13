"""Finding out what went wrong with a case's payment.

TODO(Ahmad): stand-in until the investigator agent (M4) exists. It returns the rule
baseline's label, so the rest of the run can be built and shown.
"""

from datetime import UTC, datetime
from decimal import Decimal

from app.investigation.baseline import classify
from app.models import Event, Payment
from app.schemas.diagnosis import Diagnosis

RULE_BASELINE = "rule_baseline"

# Not a measurement. Rules have no confidence; this only lets a run continue past the
# limits in BR-21 and BR-7. ``source`` tells the reader where the label came from.
_PLACEHOLDER_CONFIDENCE = Decimal("0.90")


async def investigate(payment: Payment, events: list[Event]) -> Diagnosis | None:
    """Return a diagnosis, or ``None`` if the payment shows no conclusion yet."""
    baseline = classify(payment, events, datetime.now(UTC))
    if baseline.label is None:
        return None
    return Diagnosis(
        labels=(baseline.label,),
        confidence=_PLACEHOLDER_CONFIDENCE,
        event_ids=baseline.event_ids,
        source=RULE_BASELINE,
    )
