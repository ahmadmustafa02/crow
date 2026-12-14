from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import enum_column, utc_timestamp
from app.domain.enums import DifferenceKind, Rail


class Reconciliation(Base):
    """One day's payments on a rail, compared with the settlement file of that rail."""

    __tablename__ = "reconciliations"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    rail: Mapped[Rail] = mapped_column(enum_column(Rail, "rail"))
    day: Mapped[date] = mapped_column(comment="In Pakistan time.")
    file_name: Mapped[str] = mapped_column(String(200))
    file_hash: Mapped[str] = mapped_column(String(64))
    payments: Mapped[int] = mapped_column(comment="Compared, whichever side had them.")
    agreed: Mapped[int]
    amount: Mapped[Decimal] = mapped_column(
        Numeric(17, 2), comment="Of the day's payments that arrived, by our own records."
    )
    checked_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    checked_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())
    claim: Mapped[str | None] = mapped_column(
        Text, comment="The message to the rail. Null if there is nothing to claim."
    )
    claim_hash: Mapped[str | None] = mapped_column(String(64))
    claimed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    claimed_at: Mapped[datetime | None] = mapped_column(utc_timestamp())

    __table_args__ = (
        CheckConstraint("agreed BETWEEN 0 AND payments", name="agreed_range"),
        CheckConstraint("file_hash ~ '^[0-9a-f]{64}$'", name="file_hash_hex"),
        CheckConstraint("(claimed_by IS NULL) = (claimed_at IS NULL)", name="claimed_by_someone"),
        CheckConstraint("claimed_at IS NULL OR claim_hash IS NOT NULL", name="claimed_something"),
        Index(None, "rail", "day"),
    )


class ReconciliationDifference(Base):
    """A payment on which the file and our records do not agree."""

    __tablename__ = "reconciliation_differences"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    reconciliation_id: Mapped[UUID] = mapped_column(ForeignKey("reconciliations.id"))
    position: Mapped[int] = mapped_column(
        comment="Its place among the compared payments, by time and from 0."
    )
    kind: Mapped[DifferenceKind] = mapped_column(enum_column(DifferenceKind, "difference_kind"))
    reference: Mapped[str] = mapped_column(String(35))
    payment_id: Mapped[UUID | None] = mapped_column(ForeignKey("payments.id"))
    bank: Mapped[str] = mapped_column(String(32))
    sent_at: Mapped[datetime] = mapped_column(utc_timestamp())
    our_amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    file_amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    gap: Mapped[Decimal] = mapped_column(Numeric(15, 2), comment="The money that is off.")
    claimed_in: Mapped[UUID | None] = mapped_column(
        ForeignKey("reconciliations.id"), comment="The check whose claim reported it."
    )

    __table_args__ = (
        CheckConstraint("gap >= 0", name="gap_not_negative"),
        CheckConstraint(
            "our_amount IS NOT NULL OR file_amount IS NOT NULL", name="known_to_someone"
        ),
        Index(None, "reconciliation_id", "position"),
        Index(None, "payment_id"),
        Index(None, "claimed_in"),
    )
