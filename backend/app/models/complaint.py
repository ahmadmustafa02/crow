from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import enum_column, utc_timestamp
from app.domain.enums import ComplaintChannel, SlaCategory


class Complaint(Base):
    """A customer complaint exactly as captured at intake. Never edited after creation."""

    __tablename__ = "complaints"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"))
    external_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    customer_reference: Mapped[str] = mapped_column(String(64))
    channel: Mapped[ComplaintChannel] = mapped_column(
        enum_column(ComplaintChannel, "complaint_channel")
    )
    received_at: Mapped[datetime] = mapped_column(utc_timestamp())
    sla_category: Mapped[SlaCategory] = mapped_column(enum_column(SlaCategory, "sla_category"))
    text: Mapped[str] = mapped_column(Text)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    transaction_at: Mapped[datetime | None] = mapped_column(utc_timestamp())
    transaction_date: Mapped[date | None]
    sender_account: Mapped[str | None] = mapped_column(String(34))
    beneficiary_account: Mapped[str | None] = mapped_column(String(34))
    counterparty_institution: Mapped[str | None] = mapped_column(String(32))
    reference: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())

    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        Index(None, "case_id"),
        Index(None, "customer_reference", "received_at"),
    )
