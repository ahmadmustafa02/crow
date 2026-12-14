from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.domain.enums import DifferenceKind, PaymentState, Rail
from app.reconciliation.claim import hash_claim, write_claim
from app.reconciliation.matching import Difference, OwnPayment, compare
from app.reconciliation.settlement_file import FileLine

NOON = datetime(2026, 12, 14, 7, tzinfo=UTC)


def own(
    number: int,
    amount: str = "5000",
    state: PaymentState = PaymentState.CREDITED,
    *,
    is_of_the_day: bool = True,
) -> OwnPayment:
    return OwnPayment(
        id=uuid4(),
        reference=f"{number:012d}",
        amount=Decimal(amount),
        bank="HBL",
        state=state,
        sent_at=NOON + timedelta(minutes=number),
        is_of_the_day=is_of_the_day,
    )


def line(number: int, amount: str = "5000") -> FileLine:
    return FileLine(f"{number:012d}", NOON + timedelta(minutes=number), "HBL", Decimal(amount))


def only(differences: list[Difference]) -> Difference:
    assert len(differences) == 1
    return differences[0]


def test_equal_sides_agree() -> None:
    result = compare([own(1), own(2)], [line(2), line(1)])

    assert (result.payments, result.agreed, result.differences) == (2, 2, [])


@pytest.mark.parametrize(
    ("payments", "lines", "kind", "gap"),
    [
        ([own(1), own(2)], [line(1)], DifferenceKind.MISSING, 5000),
        ([own(1)], [line(1), line(2, "700")], DifferenceKind.UNKNOWN, 700),
        ([own(1)], [line(1), line(1)], DifferenceKind.PAID_TWICE, 5000),
        ([own(1)], [line(1, "50000")], DifferenceKind.WRONG_AMOUNT, 45000),
        ([own(1)], [line(1, "4999.50")], DifferenceKind.WRONG_AMOUNT, Decimal("0.50")),
        ([own(1, state=PaymentState.FAILED)], [line(1)], DifferenceKind.REFUNDED, 5000),
        ([own(1, state=PaymentState.REVERSED)], [line(1)], DifferenceKind.REFUNDED, 5000),
        ([own(1, state=PaymentState.IN_TRANSIT)], [line(1)], DifferenceKind.FOUND, 0),
    ],
)
def test_finds_what_is_wrong(
    payments: list[OwnPayment], lines: list[FileLine], kind: DifferenceKind, gap: Decimal
) -> None:
    difference = only(compare(payments, lines).differences)

    assert (difference.kind, difference.gap) == (kind, gap)


@pytest.mark.parametrize(
    "payment",
    [
        own(2, state=PaymentState.FAILED),
        own(2, state=PaymentState.REVERSED),
        own(2, state=PaymentState.IN_TRANSIT),
        own(2, is_of_the_day=False),
    ],
)
def test_file_need_not_have_what_did_not_arrive_that_day(payment: OwnPayment) -> None:
    result = compare([own(1), payment], [line(1)])

    assert (result.payments, result.differences) == (1, [])


def test_payment_around_midnight_may_be_in_the_file() -> None:
    assert compare([own(1, is_of_the_day=False)], [line(1)]).differences == []


def test_reused_reference_goes_to_the_payment_that_fits() -> None:
    yesterday, today = own(1, "900", is_of_the_day=False), own(1, "5000")

    assert compare([yesterday, today], [line(1)]).differences == []


def test_payment_without_a_reference_cannot_be_found() -> None:
    nameless = OwnPayment(uuid4(), None, Decimal(10), "HBL", PaymentState.CREDITED, NOON, True)

    assert only(compare([nameless], [line(1, "1")]).differences[:1]).reference == "none"


def test_positions_follow_the_time() -> None:
    result = compare([own(3), own(1), own(2)], [line(3), line(1)])

    assert (result.payments, only(result.differences).position) == (3, 1)


def test_claim_states_each_fault_and_leaves_out_what_was_found() -> None:
    result = compare(
        [own(1), own(2), own(3), own(4, state=PaymentState.IN_TRANSIT)],
        [line(1), line(1), line(2, "50000"), line(4), line(5, "700")],
    )

    claim = write_claim(Rail.ONELINK_IBFT, NOON.date(), result.agreed, result.differences)

    assert claim is not None
    assert claim.splitlines() == [
        "To the 1LINK settlement desk",
        "",
        "We compared your settlement file for 14 December 2026 with our records. "
        "1 payment agrees. These 4 do not:",
        "",
        "1. RRN 000000000002, HBL: your file has PKR 50,000, but we sent PKR 5,000.",
        "2. RRN 000000000001, HBL: your file has PKR 5,000 more than once. We sent it once.",
        "3. RRN 000000000003, HBL: PKR 5,000 was confirmed to us, but it is not in your file.",
        "4. RRN 000000000005, HBL: your file has PKR 700, but we did not send this payment.",
        "",
        "Please check them and tell us what you correct.",
    ]


def test_nothing_is_claimed_when_money_was_only_found() -> None:
    result = compare([own(1, state=PaymentState.IN_TRANSIT)], [line(1)])

    assert write_claim(Rail.RAAST, NOON.date(), result.agreed, result.differences) is None


def test_claim_hash_belongs_to_one_check() -> None:
    check_id = uuid4()

    assert hash_claim(check_id, "text") == hash_claim(check_id, "text")
    assert hash_claim(check_id, "text") != hash_claim(uuid4(), "text")
    assert hash_claim(check_id, "text") != hash_claim(check_id, "text!")
