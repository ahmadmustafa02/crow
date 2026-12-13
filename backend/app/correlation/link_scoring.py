"""Deciding which payment a complaint is about."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.correlation.rules import (
    AUTO_THRESHOLD,
    DUPLICATE_WINDOW,
    LINK_MARGIN,
    LINK_TIME_TOLERANCE,
    PAKISTAN_TIME,
    REVIEW_THRESHOLD,
)
from app.correlation.scoring import same_account
from app.domain.enums import CaseStatus, LinkSignal, PaymentState
from app.models import Complaint, Payment

# BR-55.
SIGNAL_WEIGHTS = {
    LinkSignal.AMOUNT: Decimal("0.35"),
    LinkSignal.ACCOUNT: Decimal("0.30"),
    LinkSignal.TIME: Decimal("0.20"),
    LinkSignal.INSTITUTION: Decimal("0.15"),
    # Not in BR-55, so it adds nothing to the score. See ``LinkMatch.is_identified``.
    LinkSignal.REFERENCE: Decimal(0),
}


@dataclass(frozen=True, slots=True)
class LinkMatch:
    payment: Payment
    signals: frozenset[LinkSignal]

    @property
    def score(self) -> Decimal:
        return sum((SIGNAL_WEIGHTS[signal] for signal in self.signals), Decimal(0))

    @property
    def is_plausible(self) -> bool:
        return LinkSignal.REFERENCE in self.signals or self.score >= REVIEW_THRESHOLD

    @property
    def is_identified(self) -> bool:
        """The customer quoted this payment's own reference, and the amount agrees.

        The amount is required because a reference alone could be mistyped, or be one
        that the customer saw on somebody else's receipt.
        """
        return self.signals >= {LinkSignal.REFERENCE, LinkSignal.AMOUNT}


@dataclass(frozen=True, slots=True)
class LinkDecision:
    linked: LinkMatch | None = None
    candidates: Sequence[LinkMatch] = ()
    """Plausible payments, best first. Without a link, a person chooses between them."""

    @property
    def payment_ids(self) -> set[UUID]:
        """Every payment the complaint could still be about."""
        if self.linked is not None:
            return {self.linked.payment.id}
        return {candidate.payment.id for candidate in self.candidates}

    @property
    def status(self) -> CaseStatus:
        if self.linked is not None:
            return CaseStatus.INVESTIGATING
        return CaseStatus.AWAITING_LINK_REVIEW if self.candidates else CaseStatus.UNLINKED


def match(complaint: Complaint, payment: Payment) -> LinkMatch:
    """Score one payment. A detail the customer did not give never counts as agreeing."""
    agreements = {
        LinkSignal.AMOUNT: complaint.amount == payment.amount,
        LinkSignal.ACCOUNT: _accounts_agree(complaint, payment),
        LinkSignal.TIME: _times_agree(complaint, payment),
        LinkSignal.INSTITUTION: complaint.counterparty_institution is not None
        and complaint.counterparty_institution == payment.beneficiary_institution,
        LinkSignal.REFERENCE: complaint.reference is not None
        and complaint.reference in (payment.rrn, payment.end_to_end_id),
    }
    return LinkMatch(payment, frozenset(signal for signal, agrees in agreements.items() if agrees))


def decide(matches: Iterable[LinkMatch]) -> LinkDecision:
    """Link, ask a person to choose, or leave unlinked (BR-18)."""
    ranked = sorted(
        (item for item in matches if item.is_plausible),
        key=lambda item: (item.is_identified, item.score, item.payment.id),
        reverse=True,
    )
    if not ranked:
        return LinkDecision()

    best = ranked[0]
    # Both halves of a duplicate charge fit the complaint equally well. They are one
    # incident, so they do not make the link ambiguous.
    incident = [best] + [other for other in ranked[1:] if _same_incident(best, other)]
    rivals = [other for other in ranked[1:] if other not in incident]

    if best.is_identified:
        is_clear = not any(rival.is_identified for rival in rivals)
    else:
        is_clear = best.score >= AUTO_THRESHOLD and all(
            best.score - rival.score >= LINK_MARGIN for rival in rivals
        )
    return LinkDecision(linked=_in_dispute(incident) if is_clear else None, candidates=ranked)


def _accounts_agree(complaint: Complaint, payment: Payment) -> bool:
    """Every account the customer gave must fit, in full or as its last digits."""
    stated = [
        (complaint.sender_account, payment.sender_account),
        (complaint.beneficiary_account, payment.beneficiary_account),
    ]
    checks = [
        recorded is not None and same_account(recorded, given)
        for given, recorded in stated
        if given is not None
    ]
    return bool(checks) and all(checks)


def _times_agree(complaint: Complaint, payment: Payment) -> bool:
    if complaint.transaction_at is not None:
        return abs(complaint.transaction_at - payment.first_event_at) <= LINK_TIME_TOLERANCE
    paid_on = payment.first_event_at.astimezone(PAKISTAN_TIME).date()
    return complaint.transaction_date == paid_on


def _same_incident(left: LinkMatch, right: LinkMatch) -> bool:
    return (
        left.payment.is_duplicate
        and right.payment.is_duplicate
        and abs(left.payment.first_event_at - right.payment.first_event_at) <= DUPLICATE_WINDOW
        and left.payment.amount == right.payment.amount
        and left.payment.sender_account == right.payment.sender_account
        and left.payment.beneficiary_account == right.payment.beneficiary_account
    )


def _in_dispute(incident: Sequence[LinkMatch]) -> LinkMatch:
    """Of a duplicate charge, pick the payment that was not delivered."""
    undelivered = [item for item in incident if item.payment.state is not PaymentState.CREDITED]
    return max(undelivered or incident, key=lambda item: item.payment.first_event_at)
