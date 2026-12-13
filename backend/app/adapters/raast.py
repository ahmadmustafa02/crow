from enum import StrEnum

from app.adapters.base import SourceRecord, event_id
from app.adapters.http import HttpSourceAdapter
from app.domain.enums import EventType, Rail, SourceSystem
from app.schemas import EventIn


class _Status(StrEnum):
    """ISO 20022 payment status codes, and ``RTND`` for a returned payment."""

    ACSP = "ACSP"
    ACCC = "ACCC"
    RJCT = "RJCT"
    RTND = "RTND"


_EVENT_TYPES = {
    _Status.ACSP: EventType.FORWARDED,
    _Status.ACCC: EventType.CREDITED,
    _Status.RJCT: EventType.FAILED,
    _Status.RTND: EventType.REVERSED,
}


class _Record(SourceRecord):
    message_id: str
    end_to_end_id: str
    status: _Status
    status_time: str
    amount: str
    debtor_account: str
    debtor_agent: str
    creditor_account: str | None = None
    creditor_agent: str | None = None
    reason_code: str | None = None


class RaastAdapter(HttpSourceAdapter):
    """Reads payment status messages from Raast."""

    source_system = SourceSystem.RAAST

    def normalise(self, raw: str) -> EventIn:
        record = _Record.model_validate_json(raw)
        event_type = _EVENT_TYPES[record.status]
        return EventIn.model_validate(
            {
                "source_system": self.source_system,
                "source_event_id": event_id(record.message_id, event_type),
                "rail": Rail.RAAST,
                "event_type": event_type,
                "occurred_at": record.status_time,
                "amount": record.amount,
                "sender_account": record.debtor_account,
                "sender_institution": record.debtor_agent,
                "beneficiary_account": record.creditor_account,
                "beneficiary_institution": record.creditor_agent,
                "end_to_end_id": record.end_to_end_id,
                "response_code": record.reason_code,
                "raw_payload": raw,
            }
        )
