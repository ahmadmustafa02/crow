import json
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.adapters.raast import RaastAdapter
from app.domain.enums import EventType, Rail
from app.mocks.scenario import BENEFICIARY_IBAN, WALLET_NUMBER

RAAST: dict[str, Any] = {
    "messageId": "RM-1",
    "endToEndId": "E2E-1",
    "status": "ACSP",
    "statusTime": "2026-11-10T14:00:01+05:00",
    "amount": "1500.50",
    "debtorAccount": WALLET_NUMBER,
    "debtorAgent": "KESTREL",
    "creditorAccount": BENEFICIARY_IBAN,
    "creditorAgent": "HBL",
}


@pytest.mark.parametrize(
    ("status", "event_type"),
    [
        ("ACSP", EventType.FORWARDED),
        ("ACCC", EventType.CREDITED),
        ("RJCT", EventType.FAILED),
        ("RTND", EventType.REVERSED),
    ],
)
def test_raast_record(status: str, event_type: EventType) -> None:
    event = RaastAdapter(httpx.AsyncClient(), "http://source.test").normalise(
        json.dumps(RAAST | {"status": status})
    )

    assert event.rail is Rail.RAAST
    assert event.event_type is event_type
    assert event.end_to_end_id == "E2E-1"
    assert event.amount == Decimal("1500.50")
