from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Index, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import TimestampMixin, enum_column, utc_timestamp
from app.domain.enums import PaymentState, Rail


class Payment(TimestampMixin, Base):
    """A correlated payment timeline. Written only by the correlation engine."""

    __tablename__ = "payments"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rail: Mapped[Rail] = mapped_column(enum_column(Rail, "rail"))
    state: Mapped[PaymentState] = mapped_column(enum_column(PaymentState, "payment_state"))
    amount: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    currency: Mapped[str] = mapped_column(String(3), server_default="PKR")
    sender_account: Mapped[str] = mapped_column(String(34))
    sender_institution: Mapped[str] = mapped_column(String(32))
    beneficiary_account: Mapped[str | None] = mapped_column(String(34))
    beneficiary_institution: Mapped[str | None] = mapped_column(String(32))
    rrn: Mapped[str | None] = mapped_column(String(12))
    stan: Mapped[str | None] = mapped_column(String(6))
    end_to_end_id: Mapped[str | None] = mapped_column(String(35))
    is_stuck: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    is_duplicate: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    has_amount_mismatch: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    first_event_at: Mapped[datetime] = mapped_column(utc_timestamp())
    last_event_at: Mapped[datetime] = mapped_column(utc_timestamp())

    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("last_event_at >= first_event_at", name="event_window_ordered"),
        Index(None, "rrn"),
        Index(None, "stan"),
        Index(None, "sender_account", "first_event_at"),
        # Serves the stuck-payment sweep, which only looks at open payments.
        Index(
            "ix_payments_open_first_event_at",
            "first_event_at",
            postgresql_where=text("state IN ('sent', 'in_transit')"),
        ),
    )
