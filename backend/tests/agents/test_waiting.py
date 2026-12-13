from datetime import timedelta
from typing import Any

import pytest

from app.agents.waiting import is_processing
from app.domain.enums import PaymentState, Rail
from tests.factories import at, payment


@pytest.mark.parametrize(("minutes", "expected"), [(29, True), (30, False), (31, False)])
def test_payment_is_processing_until_it_is_overdue(minutes: int, expected: bool) -> None:
    moving = payment(state=PaymentState.IN_TRANSIT, outcome_due_at=at(30))

    assert is_processing(moving, at(minutes)) is expected


@pytest.mark.parametrize(
    "fields",
    [
        {"state": PaymentState.CREDITED},
        {"state": PaymentState.FAILED},
        {"state": PaymentState.REVERSED},
        {"is_duplicate": True, "outcome_due_at": at(30)},
    ],
)
def test_payment_with_something_to_conclude_is_not_processing(fields: dict[str, Any]) -> None:
    assert not is_processing(payment(**fields), at(1))


def test_payment_without_a_due_time_gets_the_period_of_its_rail() -> None:
    submitted = payment(rail=Rail.RAAST)

    assert is_processing(submitted, at(10) - timedelta(seconds=1))
    assert not is_processing(submitted, at(10))
