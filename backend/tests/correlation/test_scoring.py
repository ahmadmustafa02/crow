from decimal import Decimal
from typing import Any

import pytest

from app.correlation.scoring import Candidate, Decision, decide, same_account
from app.domain.enums import CorrelationOutcome, EventType, Rail, SourceSystem
from app.models import Payment
from tests.factories import event_in, payment

NO_REFERENCE: dict[str, Any] = {"rrn": None, "stan": None, "end_to_end_id": None}
OTHER_ACCOUNT = "03111111111"


def _decide(
    target: Payment | list[Payment],
    *,
    minutes: float = 1,
    recorded: frozenset[tuple[SourceSystem, EventType]] = frozenset(),
    **event_fields: Any,
) -> Decision:
    payments = target if isinstance(target, list) else [target]
    return decide(
        event_in(EventType.FORWARDED, minutes, **event_fields),
        [Candidate(candidate, recorded) for candidate in payments],
    )


def test_full_agreement_attaches() -> None:
    target = payment()

    decision = _decide(target)

    assert decision.outcome is CorrelationOutcome.ATTACHED
    assert decision.payment is target
    assert decision.score == Decimal("1.00")


def test_late_event_with_matching_reference_attaches_at_the_threshold() -> None:
    decision = _decide(payment(), minutes=180)

    assert decision.outcome is CorrelationOutcome.ATTACHED
    assert decision.score == Decimal("0.85")


def test_matching_reference_with_different_amount_attaches() -> None:
    decision = _decide(payment(), amount=Decimal("4500.00"))

    assert decision.outcome is CorrelationOutcome.ATTACHED
    assert decision.score == Decimal("0.75")


def test_different_reference_is_a_different_payment() -> None:
    decision = _decide(payment(), rrn="999999999999")

    assert decision.outcome is CorrelationOutcome.NEW_TIMELINE


def test_stronger_reference_decides_when_a_weaker_one_differs() -> None:
    decision = _decide(payment(), stan="999999")

    assert decision.outcome is CorrelationOutcome.ATTACHED


def test_reused_stan_on_another_day_is_a_different_payment() -> None:
    decision = _decide(payment(rrn=None), minutes=3 * 24 * 60, rrn=None)

    assert decision.outcome is CorrelationOutcome.NEW_TIMELINE


def test_without_references_amount_account_and_time_are_enough() -> None:
    target = payment(**NO_REFERENCE)

    decision = _decide(target)

    assert decision.outcome is CorrelationOutcome.ATTACHED
    assert decision.payment is target
    assert decision.score == Decimal("0.60")


def test_without_references_two_equal_candidates_go_to_review() -> None:
    decision = _decide([payment(**NO_REFERENCE), payment(**NO_REFERENCE)])

    assert decision.outcome is CorrelationOutcome.IN_REVIEW
    assert decision.payment is None


def test_without_references_a_repeated_step_is_a_second_payment() -> None:
    recorded = frozenset({(SourceSystem.ONELINK, EventType.FORWARDED)})

    decision = _decide(payment(**NO_REFERENCE), recorded=recorded)

    assert decision.outcome is CorrelationOutcome.NEW_TIMELINE


def test_matching_reference_with_different_account_goes_to_review() -> None:
    decision = _decide(payment(), sender_account=OTHER_ACCOUNT)

    assert decision.outcome is CorrelationOutcome.IN_REVIEW
    assert decision.score == Decimal("0.80")


@pytest.mark.parametrize(
    "event_fields",
    [
        {"rail": Rail.RAAST},
        {**NO_REFERENCE, "sender_account": OTHER_ACCOUNT},
        {**NO_REFERENCE, "amount": Decimal("100.00")},
        {**NO_REFERENCE, "minutes": 16},
    ],
)
def test_weak_agreement_starts_a_new_timeline(event_fields: dict[str, Any]) -> None:
    assert _decide(payment(), **event_fields).outcome is CorrelationOutcome.NEW_TIMELINE


@pytest.mark.parametrize(("minutes", "attaches"), [(15, True), (15.01, False), (-15, True)])
def test_time_window_is_inclusive(minutes: float, attaches: bool) -> None:
    decision = _decide(payment(**NO_REFERENCE), minutes=minutes)

    assert (decision.outcome is CorrelationOutcome.ATTACHED) is attaches


def test_no_candidates_starts_a_new_timeline() -> None:
    assert _decide([]).outcome is CorrelationOutcome.NEW_TIMELINE


def test_iban_matches_the_account_number_it_contains() -> None:
    assert same_account("PK36HABB0000001123456702", "1123456702")
    assert not same_account("PK36HABB0000001123456702", "1123456703")
