from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import enum_column, utc_timestamp
from app.domain.enums import (
    CorrelationOutcome,
    EventType,
    Rail,
    SourceSystem,
)


class Event(Base):
    """A canonical payment event. The raw payload columns are immutable once written."""

    __tablename__ = "events"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_system: Mapped[SourceSystem] = mapped_column(enum_column(SourceSystem, "source_system"))
    source_event_id: Mapped[str] = mapped_column(String(128))
    rail: Mapped[Rail] = mapped_column(enum_column(Rail, "rail"))
    event_type: Mapped[EventType] = mapped_column(enum_column(EventType, "event_type"))
    occurred_at: Mapped[datetime] = mapped_column(utc_timestamp())
    ingested_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    currency: Mapped[str] = mapped_column(String(3), server_default="PKR")
    sender_account: Mapped[str] = mapped_column(String(34))
    sender_institution: Mapped[str] = mapped_column(String(32))
    beneficiary_account: Mapped[str | None] = mapped_column(String(34))
    beneficiary_institution: Mapped[str | None] = mapped_column(String(32))
    rrn: Mapped[str | None] = mapped_column(String(12))
    stan: Mapped[str | None] = mapped_column(String(6))
    end_to_end_id: Mapped[str | None] = mapped_column(String(35))
    response_code: Mapped[str | None] = mapped_column(String(8))
    raw_payload: Mapped[str] = mapped_column(Text, deferred=True)
    raw_payload_sha256: Mapped[str] = mapped_column(String(64))
    payment_id: Mapped[UUID | None] = mapped_column(ForeignKey("payments.id"))
    correlation_outcome: Mapped[CorrelationOutcome] = mapped_column(
        enum_column(CorrelationOutcome, "correlation_outcome")
    )
    correlation_score: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    correlation_signals: Mapped[list[str]] = mapped_column(ARRAY(String(16)), default=list)

    __table_args__ = (
        # Idempotent ingest: a redelivered source record maps to the existing row.
        UniqueConstraint("source_system", "source_event_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
        # The database recomputes the digest, so a wrong or missing hash can never be stored.
        CheckConstraint(
            "raw_payload_sha256 = encode(sha256(convert_to(raw_payload, 'UTF8')), 'hex')",
            name="raw_payload_sha256_matches",
        ),
        CheckConstraint(
            "(correlation_outcome = 'in_review') = (payment_id IS NULL)",
            name="payment_unless_in_review",
        ),
        Index(None, "payment_id", "occurred_at"),
        Index(None, "rrn"),
        Index(None, "stan"),
        Index(None, "sender_account", "occurred_at"),
        Index(None, "occurred_at"),
    )
