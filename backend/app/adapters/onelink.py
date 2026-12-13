from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints

from app.adapters.base import SourceRecord, event_id
from app.adapters.http import HttpSourceAdapter
from app.domain.enums import EventType, Rail, SourceSystem
from app.schemas import EventIn


class _Status(StrEnum):
    FORWARDED = "FORWARDED"
    TIMEOUT = "TIMEOUT"
    CREDITED = "CREDITED"
    REJECTED = "REJECTED"
    REVERSED = "REVERSED"


_EVENT_TYPES = {
    _Status.FORWARDED: EventType.FORWARDED,
    _Status.TIMEOUT: EventType.TIMED_OUT,
    _Status.CREDITED: EventType.CREDITED,
    _Status.REJECTED: EventType.FAILED,
    _Status.REVERSED: EventType.REVERSED,
}


class _Record(SourceRecord):
    transaction_id: str
    status: _Status
    status_time: str
    amount: Annotated[str, StringConstraints(pattern=r"^[0-9]{12}$")]
    """ISO 8583 field 4: twelve digits, in paisa."""
    from_account: str
    from_bank: str
    to_account: str | None = None
    to_bank: str | None = None
    rrn: str | None = None
    stan: str | None = None
    response_code: str | None = None


class OneLinkAdapter(HttpSourceAdapter):
    """Reads 1IBFT transfer statuses from the 1LINK switch."""

    source_system = SourceSystem.ONELINK

    def normalise(self, raw: str) -> EventIn:
        record = _Record.model_validate_json(raw)
        event_type = _EVENT_TYPES[record.status]
        return EventIn.model_validate(
            {
                "source_system": self.source_system,
                "source_event_id": event_id(record.transaction_id, event_type),
                "rail": Rail.ONELINK_IBFT,
                "event_type": event_type,
                "occurred_at": record.status_time,
                "amount": Decimal(record.amount) / 100,
                "sender_account": record.from_account,
                "sender_institution": record.from_bank,
                "beneficiary_account": record.to_account,
                "beneficiary_institution": record.to_bank,
                "rrn": record.rrn,
                "stan": record.stan,
                "response_code": record.response_code,
                "raw_payload": raw,
            }
        )
