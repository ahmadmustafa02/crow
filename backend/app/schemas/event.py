"""Canonical payment event: the one shape every source is normalised into.

Adapters and the simulator submit :class:`EventIn`. Correlation, the investigator and
the verifier read :class:`Event`. Fields a source does not provide are ``None``; a
field is never filled with a guessed value.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator

from app.domain.enums import (
    CorrelationOutcome,
    CorrelationSignal,
    EventType,
    PaymentState,
    Rail,
    SourceSystem,
)
from app.domain.types import (
    AccountId,
    Amount,
    EndToEndId,
    InstitutionCode,
    Rrn,
    Score,
    Sha256Hex,
    Stan,
    UtcDatetime,
)
from app.schemas.base import InputModel, ReadModel, reject_future

MAX_RAW_PAYLOAD_CHARS = 65_536

# Overrides the model-wide whitespace stripping: the raw payload must be byte-for-byte
# what the source sent, or its digest stops matching.
RawPayload = Annotated[str, StringConstraints(strip_whitespace=False)]


class _EventFields(InputModel):
    source_system: SourceSystem
    source_event_id: str = Field(
        min_length=1,
        max_length=128,
        description="The source's own identifier for this record. Unique per source; "
        "a repeated delivery with the same identifier is acknowledged and not stored twice.",
    )
    rail: Rail
    event_type: EventType
    occurred_at: UtcDatetime = Field(
        description="When the source says the event happened. Timelines are ordered by "
        "this, never by arrival time."
    )
    amount: Amount
    currency: Literal["PKR"] = "PKR"
    sender_account: AccountId
    sender_institution: InstitutionCode
    beneficiary_account: AccountId | None = None
    beneficiary_institution: InstitutionCode | None = None
    rrn: Rrn | None = None
    stan: Stan | None = None
    end_to_end_id: EndToEndId | None = Field(
        default=None,
        description="Raast end-to-end ID, or the ledger's own transaction ID for a wallet "
        "transfer. Without any reference, an event that arrives after the matching window "
        "(a late credit, a reversal) cannot be matched to its payment.",
    )
    response_code: str | None = Field(
        default=None,
        max_length=8,
        description="Switch or rail response code as reported by the source, e.g. '00' or '91'.",
    )


class EventIn(_EventFields):
    """An event as submitted by an adapter or the simulator."""

    raw_payload: RawPayload = Field(
        min_length=1,
        max_length=MAX_RAW_PAYLOAD_CHARS,
        description="The source record exactly as received (JSON, ISO 8583 rendering, CSV "
        "row, ...). Stored unmodified with its SHA-256 digest.",
    )

    # Usually local time sent as UTC, which would shift the whole timeline.
    _not_in_future = field_validator("occurred_at")(reject_future)


class Event(_EventFields, ReadModel):
    """A stored canonical event. The raw payload is served separately."""

    id: UUID
    payment_id: UUID | None
    ingested_at: UtcDatetime
    raw_payload_sha256: Sha256Hex
    correlation_outcome: CorrelationOutcome
    correlation_score: Score | None
    correlation_signals: list[CorrelationSignal]


class IngestedEvent(ReadModel):
    event: Event
    is_new: bool = Field(
        description="False when the source had already delivered this event; nothing changed."
    )


class TimelineStep(ReadModel):
    event: Event
    state: PaymentState = Field(description="The payment's state after this event.")
    is_anomaly: bool = Field(
        description="The event reported an outcome the payment could not move to."
    )
