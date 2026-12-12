from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.enums import EventType, Rail, SourceSystem
from app.schemas import EventIn


def _payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "source_system": "onelink",
        "source_event_id": "1L-20261210-000042",
        "rail": "onelink_ibft",
        "event_type": "forwarded",
        "occurred_at": "2026-12-10T14:05:09+05:00",
        "amount": "45000.00",
        "sender_account": "03001234567",
        "sender_institution": "jazzcash",
        "beneficiary_account": "PK36HABB0000001123456702",
        "beneficiary_institution": "HBL",
        "rrn": "634412345678",
        "stan": "004211",
        "response_code": "91",
        "raw_payload": '{"mti":"0210","f39":"91"}',
    }
    payload.update(overrides)
    return payload


def test_valid_event_is_parsed_and_normalised() -> None:
    event = EventIn.model_validate(_payload())

    assert event.source_system is SourceSystem.ONELINK
    assert event.rail is Rail.ONELINK_IBFT
    assert event.event_type is EventType.FORWARDED
    assert event.amount == Decimal("45000.00")
    assert event.currency == "PKR"
    assert event.sender_institution == "JAZZCASH"
    assert event.occurred_at == datetime(2026, 12, 10, 9, 5, 9, tzinfo=UTC)
    assert event.occurred_at.tzinfo is UTC


def test_raw_payload_is_kept_exactly_as_received() -> None:
    raw = '  {"mti": "0210"}\r\n'

    event = EventIn.model_validate(_payload(raw_payload=raw))

    assert event.raw_payload == raw


def test_optional_references_default_to_none() -> None:
    payload = _payload()
    for field in ("beneficiary_account", "beneficiary_institution", "rrn", "stan"):
        del payload[field]

    event = EventIn.model_validate(payload)

    assert event.rrn is None
    assert event.stan is None
    assert event.end_to_end_id is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("occurred_at", "2026-12-10T14:05:09"),  # naive timestamp
        ("amount", "0"),
        ("amount", "-10.00"),
        ("amount", "10.005"),
        ("rrn", "63441234567"),  # 11 characters
        ("stan", "42A1B0"),
        ("sender_account", "0300 12"),
        ("currency", "USD"),
        ("raw_payload", ""),
        ("source_event_id", ""),
    ],
)
def test_invalid_field_is_rejected(field: str, value: str) -> None:
    with pytest.raises(ValidationError) as excinfo:
        EventIn.model_validate(_payload(**{field: value}))

    assert excinfo.value.errors()[0]["loc"] == (field,)


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        EventIn.model_validate(_payload(customer_name="A. Khan"))


@pytest.mark.parametrize("field", ["source_event_id", "raw_payload"])
def test_nul_character_is_rejected(field: str) -> None:
    with pytest.raises(ValidationError, match="NUL"):
        EventIn.model_validate(_payload(**{field: "a\0b"}))
