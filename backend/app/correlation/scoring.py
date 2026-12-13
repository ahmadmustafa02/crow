"""Deciding which payment, if any, an event belongs to."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from app.correlation.rules import (
    AUTO_THRESHOLD,
    MATCH_WINDOW,
    REFERENCE_LIFETIME,
    REVIEW_THRESHOLD,
    STAN_LIFETIME,
)
from app.domain.enums import CorrelationOutcome, CorrelationSignal, EventType, SourceSystem
from app.models import Payment
from app.schemas import EventIn

# BR-12.
SIGNAL_WEIGHTS = {
    CorrelationSignal.REFERENCE: Decimal("0.40"),
    CorrelationSignal.AMOUNT: Decimal("0.25"),
    CorrelationSignal.ACCOUNT: Decimal("0.20"),
    CorrelationSignal.TIME_WINDOW: Decimal("0.15"),
}

_ALL_BUT_AMOUNT = frozenset(CorrelationSignal) - {CorrelationSignal.AMOUNT}
_ALL_BUT_REFERENCE = frozenset(CorrelationSignal) - {CorrelationSignal.REFERENCE}


@dataclass(frozen=True, slots=True)
class Candidate:
    payment: Payment
    recorded: frozenset[tuple[SourceSystem, EventType]]
    """Which event types each source has already reported for this payment."""


@dataclass(frozen=True, slots=True)
class Decision:
    outcome: CorrelationOutcome
    payment: Payment | None = None
    """The payment to attach to. Set only when the outcome is ``attached``."""
    score: Decimal | None = None
    signals: frozenset[CorrelationSignal] = frozenset()


@dataclass(frozen=True, slots=True)
class _Match:
    payment: Payment
    signals: frozenset[CorrelationSignal]
    has_comparable_reference: bool

    @property
    def score(self) -> Decimal:
        return sum((SIGNAL_WEIGHTS[signal] for signal in self.signals), Decimal(0))

    @property
    def is_conclusive(self) -> bool:
        # A shared reference with only the amount differing scores 0.75, but it is the
        # same payment with an amount mismatch, which is exactly what must be flagged.
        return self.score >= AUTO_THRESHOLD or self.signals == _ALL_BUT_AMOUNT

    @property
    def is_fallback(self) -> bool:
        """Everything agrees except that the two sides share no kind of reference."""
        return not self.has_comparable_reference and self.signals == _ALL_BUT_REFERENCE


def same_account(left: str, right: str) -> bool:
    """Compare accounts across formats: an IBAN ends with the account number it wraps."""
    return left.endswith(right) or right.endswith(left)


def decide(event: EventIn, candidates: Iterable[Candidate]) -> Decision:
    """Attach the event, queue it for review, or start a new timeline (BR-12).

    Two cases depart from the plain score:

    * Events whose references differ are never the same payment. Scoring alone would send
      the second debit of a duplicate transfer to review instead of recording it.
    * When the two sides share no kind of reference, amount, account and time together are
      enough, provided exactly one payment fits.
    """
    matches = [match for candidate in candidates if (match := _match(event, candidate))]
    matches.sort(key=lambda match: match.score, reverse=True)

    preferred = [match for match in matches if match.is_conclusive] or [
        match for match in matches if match.is_fallback
    ]
    if preferred:
        best = preferred[0]
        is_ambiguous = len(preferred) > 1 and preferred[1].score == best.score
        if not is_ambiguous:
            return Decision(CorrelationOutcome.ATTACHED, best.payment, best.score, best.signals)

    if matches and matches[0].score >= REVIEW_THRESHOLD:
        best = matches[0]
        return Decision(CorrelationOutcome.IN_REVIEW, score=best.score, signals=best.signals)
    return Decision(CorrelationOutcome.NEW_TIMELINE)


def _match(event: EventIn, candidate: Candidate) -> _Match | None:
    """Score one candidate, or return ``None`` if it cannot be the same payment."""
    payment = candidate.payment
    if event.rail != payment.rail:
        return None

    reference = _references_agree(event, payment)
    if reference is False:
        return None
    if reference is None and (event.source_system, event.event_type) in candidate.recorded:
        # One source reports each step of a payment once, so without a reference to say
        # otherwise a second debit is a second payment.
        return None

    signals = set()
    if reference:
        signals.add(CorrelationSignal.REFERENCE)
    if event.amount == payment.amount:
        signals.add(CorrelationSignal.AMOUNT)
    if _accounts_agree(event, payment):
        signals.add(CorrelationSignal.ACCOUNT)
    if _distance(event, payment) <= MATCH_WINDOW[event.rail]:
        signals.add(CorrelationSignal.TIME_WINDOW)
    return _Match(payment, frozenset(signals), has_comparable_reference=reference is not None)


def _references_agree(event: EventIn, payment: Payment) -> bool | None:
    """Compare the strongest reference both sides carry; ``None`` if they share no kind."""
    distance = _distance(event, payment)
    for left, right, lifetime in (
        (event.end_to_end_id, payment.end_to_end_id, REFERENCE_LIFETIME),
        (event.rrn, payment.rrn, REFERENCE_LIFETIME),
        (event.stan, payment.stan, STAN_LIFETIME),
    ):
        if left is not None and right is not None:
            return left == right and distance <= lifetime
    return None


def _accounts_agree(event: EventIn, payment: Payment) -> bool:
    if not same_account(event.sender_account, payment.sender_account):
        return False
    if event.beneficiary_account is None or payment.beneficiary_account is None:
        return True
    return same_account(event.beneficiary_account, payment.beneficiary_account)


def _distance(event: EventIn, payment: Payment) -> timedelta:
    """How far outside the timeline's current span the event falls."""
    return max(
        payment.first_event_at - event.occurred_at,
        event.occurred_at - payment.last_event_at,
        timedelta(0),
    )
