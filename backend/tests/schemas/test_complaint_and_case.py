from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.enums import PaymentState
from app.schemas import ComplaintIn, format_case_reference


def _complaint(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "customer_reference": "KP-CUS-208817",
        "channel": "whatsapp",
        "received_at": "2026-12-10T10:00:00Z",
        "sla_category": "category_a",
        "text": "I sent 45,000 to my brother's HBL account and it never arrived.",
        "amount": "45000",
    }
    payload.update(overrides)
    return payload


def test_complaint_with_partial_details_is_accepted() -> None:
    complaint = ComplaintIn.model_validate(_complaint())

    assert complaint.transaction_at is None
    assert complaint.beneficiary_account is None


@pytest.mark.parametrize("field", ["received_at", "transaction_at"])
def test_complaint_timestamps_must_not_be_in_the_future(field: str) -> None:
    future = (datetime.now(UTC) + timedelta(hours=1)).isoformat()

    with pytest.raises(ValidationError, match="must not be in the future"):
        ComplaintIn.model_validate(_complaint(**{field: future}))


def test_complaint_states_a_time_or_a_day_but_not_both() -> None:
    stated = {"transaction_at": "2026-12-10T09:00:00Z", "transaction_date": "2026-12-10"}

    with pytest.raises(ValidationError, match="not both"):
        ComplaintIn.model_validate(_complaint(**stated))


def test_case_reference_is_zero_padded() -> None:
    assert format_case_reference(123) == "CRW-000123"


@pytest.mark.parametrize(
    ("state", "terminal"),
    [
        (PaymentState.SENT, False),
        (PaymentState.IN_TRANSIT, False),
        (PaymentState.CREDITED, True),
        (PaymentState.FAILED, True),
        (PaymentState.REVERSED, True),
    ],
)
def test_terminal_payment_states(state: PaymentState, terminal: bool) -> None:
    assert state.is_terminal is terminal
