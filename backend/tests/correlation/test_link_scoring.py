from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.correlation.link_scoring import LinkDecision, decide, match
from app.domain.enums import CaseStatus, LinkSignal, PaymentState
from app.models import Payment
from tests.factories import BENEFICIARY, at, complaint, payment

OTHER_ACCOUNT = "03111111111"


def _decide(*payments: Payment, **complaint_fields: Any) -> LinkDecision:
    stated = complaint(**complaint_fields)
    return decide(match(stated, candidate) for candidate in payments)


def test_all_details_agreeing_score_one() -> None:
    result = match(complaint(), payment())

    assert result.score == Decimal("1.00")
    assert result.signals == set(LinkSignal) - {LinkSignal.REFERENCE}


@pytest.mark.parametrize(
    ("missing", "score"),
    [
        ("amount", "0.65"),
        ("transaction_at", "0.80"),
        ("counterparty_institution", "0.85"),
    ],
)
def test_missing_detail_contributes_nothing(missing: str, score: str) -> None:
    assert match(complaint(**{missing: None}), payment()).score == Decimal(score)


@pytest.mark.parametrize(
    ("accounts", "agrees"),
    [
        ({"sender_account": "4567", "beneficiary_account": None}, True),
        ({"sender_account": None, "beneficiary_account": "456702"}, True),
        ({"sender_account": "4567", "beneficiary_account": "9999"}, False),
        ({"sender_account": None, "beneficiary_account": None}, False),
    ],
)
def test_every_stated_account_must_fit(accounts: dict[str, str | None], agrees: bool) -> None:
    signals = match(complaint(**accounts), payment()).signals

    assert (LinkSignal.ACCOUNT in signals) is agrees


@pytest.mark.parametrize(("minutes", "agrees"), [(120, True), (-120, True), (121, False)])
def test_stated_time_allows_two_hours(minutes: int, agrees: bool) -> None:
    signals = match(complaint(), payment(first_event_at=at(minutes))).signals

    assert (LinkSignal.TIME in signals) is agrees


@pytest.mark.parametrize(
    ("minutes", "agrees"),
    [
        # 10 November in Pakistan runs from 19:00 UTC on the 9th to 19:00 UTC on the 10th,
        # which is 840 minutes before and 600 minutes after the default 09:00 UTC.
        (-841, False),
        (-840, True),
        (599, True),
        (600, False),
    ],
)
def test_stated_day_is_a_day_in_pakistan(minutes: int, agrees: bool) -> None:
    stated = complaint(transaction_at=None, transaction_date=date(2026, 11, 10))

    signals = match(stated, payment(first_event_at=at(minutes))).signals

    assert (LinkSignal.TIME in signals) is agrees


def test_clear_best_match_is_linked() -> None:
    right, wrong = payment(), payment(amount=Decimal("100.00"))

    decision = _decide(wrong, right)

    assert decision.linked is not None
    assert decision.linked.payment is right
    assert decision.status is CaseStatus.INVESTIGATING


def test_score_at_the_threshold_links() -> None:
    assert _decide(payment(), counterparty_institution=None).linked is not None


def test_score_below_the_threshold_needs_review() -> None:
    decision = _decide(payment(), transaction_at=None)

    assert decision.linked is None
    assert decision.status is CaseStatus.AWAITING_LINK_REVIEW


def test_two_equally_good_payments_need_review() -> None:
    decision = _decide(payment(), payment())

    assert decision.linked is None
    assert len(decision.candidates) == 2


def test_weak_matches_are_not_offered_for_review() -> None:
    decision = _decide(payment(amount=Decimal("1.00"), sender_account=OTHER_ACCOUNT))

    assert not decision.candidates
    assert decision.status is CaseStatus.UNLINKED


def test_duplicate_charge_links_to_the_undelivered_payment() -> None:
    delivered = payment(is_duplicate=True, state=PaymentState.CREDITED)
    charged_again = payment(
        is_duplicate=True, state=PaymentState.IN_TRANSIT, first_event_at=at(2), last_event_at=at(2)
    )

    decision = _decide(delivered, charged_again)

    assert decision.linked is not None
    assert decision.linked.payment is charged_again


def test_separate_duplicate_charges_are_still_ambiguous() -> None:
    decision = _decide(
        payment(is_duplicate=True), payment(is_duplicate=True, first_event_at=at(60))
    )

    assert decision.linked is None


def test_quoted_reference_settles_an_ambiguous_match() -> None:
    quoted, other = payment(), payment(rrn="999999999999")

    decision = _decide(other, quoted, reference="634412345678")

    assert decision.linked is not None
    assert decision.linked.payment is quoted


def test_quoted_reference_with_another_amount_needs_review() -> None:
    decision = _decide(
        payment(),
        reference="634412345678",
        amount=Decimal("100.00"),
        sender_account=OTHER_ACCOUNT,
    )

    assert decision.status is CaseStatus.AWAITING_LINK_REVIEW


def test_iban_matches_a_bare_account_number() -> None:
    stated = complaint(sender_account=None, beneficiary_account=BENEFICIARY)

    assert LinkSignal.ACCOUNT in match(stated, payment(beneficiary_account="1123456702")).signals
