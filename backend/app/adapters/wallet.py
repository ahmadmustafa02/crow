from enum import StrEnum

from app.adapters.base import SourceRecord, event_id
from app.adapters.http import HttpSourceAdapter
from app.domain.enums import EventType, Rail, SourceSystem
from app.schemas import EventIn


class _EntryType(StrEnum):
    REQUEST = "REQUEST"
    DEBIT = "DEBIT"
    CREDIT = "CREDIT"
    REVERSAL = "REVERSAL"


_EVENT_TYPES = {
    _EntryType.REQUEST: EventType.INITIATED,
    _EntryType.DEBIT: EventType.DEBITED,
    _EntryType.CREDIT: EventType.CREDITED,
    _EntryType.REVERSAL: EventType.REVERSED,
}


class _Network(StrEnum):
    ONELINK = "1LINK"
    RAAST = "RAAST"
    INTERNAL = "INTERNAL"


_RAILS = {
    _Network.ONELINK: Rail.ONELINK_IBFT,
    _Network.RAAST: Rail.RAAST,
    _Network.INTERNAL: Rail.WALLET,
}


class _Record(SourceRecord):
    transaction_id: str
    entry_type: _EntryType
    network: _Network
    posted_at: str
    amount: str
    """Rupees with two decimal places, as text."""
    wallet: str
    institution: str
    to_account: str | None = None
    to_bank: str | None = None
    rrn: str | None = None
    stan: str | None = None
    end_to_end_id: str | None = None


class WalletAdapter(HttpSourceAdapter):
    """Reads entries from the institution's own wallet ledger."""

    source_system = SourceSystem.WALLET_LEDGER

    def normalise(self, raw: str) -> EventIn:
        record = _Record.model_validate_json(raw)
        event_type = _EVENT_TYPES[record.entry_type]
        # The rail the money travels on, not the system reporting it: correlation never
        # joins events whose rails differ.
        rail = _RAILS[record.network]
        # An internal transfer has no other reference (see ``EventIn.end_to_end_id``).
        reference = record.transaction_id if rail is Rail.WALLET else record.end_to_end_id
        return EventIn.model_validate(
            {
                "source_system": self.source_system,
                "source_event_id": event_id(record.transaction_id, event_type),
                "rail": rail,
                "event_type": event_type,
                "occurred_at": record.posted_at,
                "amount": record.amount,
                "sender_account": record.wallet,
                "sender_institution": record.institution,
                "beneficiary_account": record.to_account,
                "beneficiary_institution": record.to_bank,
                "rrn": record.rrn,
                "stan": record.stan,
                "end_to_end_id": reference,
                "raw_payload": raw,
            }
        )
