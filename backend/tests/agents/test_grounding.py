from decimal import Decimal

import pytest

from app.agents.grounding import TimelineEvent, verify_grounding
from app.agents.phrases import THANKS, allowed_phrases
from app.domain.enums import EventType
from app.schemas.draft import Draft, Sentence
from tests.factories import event

# START is 2:00 pm on 10 Nov in Pakistan.
TIMELINE: dict[str, TimelineEvent] = {
    "debit": event(EventType.DEBITED, 0),
    "forward": event(EventType.FORWARDED, 1),
    "timeout": event(EventType.TIMED_OUT, 2),
}


def _claim(text: str, event_id: str | None, event_type: EventType | None) -> Sentence:
    return Sentence(text=text, event_ids=(event_id,) if event_id else (), event_type=event_type)


DEBIT = _claim("PKR 45,000 left your JazzCash account at 2:00 pm.", "debit", EventType.DEBITED)
SENT_ON = _claim("1LINK passed it to HBL at 2:01 pm.", "forward", EventType.FORWARDED)
TIMEOUT = _claim("HBL had not answered by 2:02 pm.", "timeout", EventType.TIMED_OUT)
DATED = _claim("You sent it on 10 Nov.", "debit", EventType.DEBITED)
GREETING = Sentence(text=THANKS)


def _verify(*sentences: Sentence) -> tuple[bool, Decimal]:
    result = verify_grounding(Draft(sentences=sentences), TIMELINE, allowed_phrases("CRW-000001"))
    return result.is_pass, result.rate


# Unit Test 5 of the design specification.
def test_every_claim_cited_and_correct() -> None:
    assert _verify(GREETING, DEBIT, SENT_ON, TIMEOUT, DATED) == (True, Decimal("1.00"))


def test_wrong_amount_blocks() -> None:
    wrong = _claim("PKR 54,000 left your account.", "debit", EventType.DEBITED)

    assert _verify(wrong, SENT_ON, TIMEOUT, DATED) == (False, Decimal("0.75"))


def test_claim_without_a_citation_blocks() -> None:
    uncited = _claim("Your funds will arrive tomorrow.", None, EventType.CREDITED)

    assert _verify(DEBIT, SENT_ON, TIMEOUT, uncited) == (False, Decimal("0.75"))


@pytest.mark.parametrize(
    "text",
    [
        "PKR 45,000.01 left your account.",
        "Rs. 4,500 left your account.",
        "45001 rupees left your account.",
        "We see 54,000 leaving your account.",
        "It left your account at 2:01 pm.",
        "It left your account at 2:00 am.",
        "It left your account on 11 November.",
        "It left your Meezan Bank account.",
        "PKR 45,000 and then PKR 10 left your account.",
    ],
)
def test_one_wrong_detail_blocks(text: str) -> None:
    assert _verify(_claim(text, "debit", EventType.DEBITED)) == (False, Decimal(0))


@pytest.mark.parametrize(
    "text",
    [
        "PKR 45000 left your account.",
        "Rs 45,000.00 left your account.",
        "45,000 rupees left your account at 14:00.",
        "It left your account on 10th November at 2:00 PM.",
    ],
)
def test_ways_of_writing_the_same_fact(text: str) -> None:
    assert _verify(_claim(text, "debit", EventType.DEBITED)) == (True, Decimal(1))


def test_event_must_show_what_the_sentence_says_happened() -> None:
    assert not _verify(_claim("HBL received PKR 45,000.", "debit", EventType.CREDITED))[0]


def test_facts_from_different_events_are_not_combined() -> None:
    mixed = Sentence(
        text="PKR 45,000 left your account at 2:02 pm.",
        event_ids=("debit", "timeout"),
        event_type=EventType.DEBITED,
    )

    assert not _verify(mixed)[0]


@pytest.mark.parametrize(
    "text",
    [
        "Your money has been refunded.",
        "Your money has not been lost.",
        "HBL has your money.",
        "You will get Rs 45,000.",
        "By 5:00 pm.",
        f"{THANKS} Your money is safe.",
        "Ref CRW-000002.",
    ],
)
def test_uncited_sentence_outside_the_list_blocks(text: str) -> None:
    assert _verify(DEBIT, Sentence(text=text)) == (False, Decimal("0.50"))


def test_reference_of_the_case_needs_no_proof() -> None:
    assert _verify(DEBIT, Sentence(text="Ref CRW-000001.")) == (True, Decimal(1))


def test_citing_an_unknown_event_blocks() -> None:
    assert not _verify(_claim("PKR 45,000 left.", "invented", EventType.DEBITED))[0]


def test_reply_that_claims_nothing_does_not_pass() -> None:
    assert _verify(GREETING) == (False, Decimal(0))


@pytest.mark.parametrize(
    "text",
    [
        "Your money has been refunded.",
        "PKR 45,000 was returned to you.",
        "HBL received PKR 45,000.",
        "PKR 45,000 left your account and reached HBL.",
        "PKR 45,000 left your account and will be back soon.",
        "PKR 45,000 left your account, but it isn\u2019t lost.",
        "PKR 45,000 left your account because of a system fault.",
        "PKR 45,000 left your account and comes back within 3 days.",
        "PKR 45,000 has not left your account.",
        "Your PKR 45,000 is in good hands.",
    ],
)
def test_true_citation_does_not_cover_another_statement(text: str) -> None:
    assert not _verify(_claim(text, "debit", EventType.DEBITED))[0]


@pytest.mark.parametrize(
    ("text", "event_id", "event_type"),
    [
        ("We can see that PKR 45,000 was taken from your account.", "debit", EventType.DEBITED),
        ("It was sent on to HBL at 2:01 pm.", "forward", EventType.FORWARDED),
        ("HBL didn\u2019t confirm it by 2:02 pm.", "timeout", EventType.TIMED_OUT),
        ("We had no answer from HBL by 2:02 pm.", "timeout", EventType.TIMED_OUT),
    ],
)
def test_own_words_for_the_cited_event_pass(
    text: str, event_id: str, event_type: EventType
) -> None:
    assert _verify(_claim(text, event_id, event_type))[0]


def test_recipients_account_is_never_called_the_customers() -> None:
    same_bank = event(EventType.CREDITED, 3, beneficiary_institution="JAZZCASH")

    def passes(text: str) -> bool:
        claim = _claim(text, "credit", EventType.CREDITED)
        return verify_grounding(
            Draft(sentences=(claim,)), {"credit": same_bank}, frozenset()
        ).is_pass

    assert passes("JazzCash credited it at 2:03 pm.")
    assert not passes("It was credited to your JazzCash account at 2:03 pm.")


@pytest.mark.parametrize(
    ("text", "event_id", "event_type"),
    [
        ("PKR 45,000 left your HBL account.", "debit", EventType.DEBITED),
        ("JazzCash had not confirmed it by 2:02 pm.", "timeout", EventType.TIMED_OUT),
    ],
)
def test_the_two_banks_cannot_be_swapped(text: str, event_id: str, event_type: EventType) -> None:
    assert not _verify(_claim(text, event_id, event_type))[0]
