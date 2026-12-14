from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import enum_column, utc_timestamp
from app.domain.enums import NoticeKind


class Incident(Base):
    """One or more routes to other banks that stopped answering."""

    __tablename__ = "incidents"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    routes: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), comment="The silent routes, each as rail:bank."
    )
    started_at: Mapped[datetime] = mapped_column(
        utc_timestamp(), comment="When the first payment without an answer was sent."
    )
    noticed_at: Mapped[datetime] = mapped_column(utc_timestamp())
    recovered_at: Mapped[datetime | None] = mapped_column(utc_timestamp())

    __table_args__ = (
        CheckConstraint("cardinality(routes) > 0", name="has_routes"),
        CheckConstraint("noticed_at >= started_at", name="noticed_after_start"),
        CheckConstraint("recovered_at >= noticed_at", name="recovered_after_notice"),
        Index(None, "noticed_at"),
    )


class IncidentPayment(Base):
    """A payment that got no answer because of an incident."""

    __tablename__ = "incident_payments"

    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id"), primary_key=True)
    payment_id: Mapped[UUID] = mapped_column(ForeignKey("payments.id"), primary_key=True)
    told_of_delay_at: Mapped[datetime | None] = mapped_column(utc_timestamp())
    told_of_arrival_at: Mapped[datetime | None] = mapped_column(utc_timestamp())

    __table_args__ = (
        Index(None, "payment_id"),
        # Nobody hears that a delay is over who never heard of the delay.
        CheckConstraint(
            "told_of_arrival_at IS NULL OR told_of_delay_at IS NOT NULL", name="delay_first"
        ),
    )


class IncidentNotice(Base):
    """A message to an incident's customers. It goes out only after a person approved it."""

    __tablename__ = "incident_notices"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id"))
    kind: Mapped[NoticeKind] = mapped_column(enum_column(NoticeKind, "notice_kind"))
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(utc_timestamp())

    __table_args__ = (
        UniqueConstraint("incident_id", "kind"),
        CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="content_hash_hex"),
        CheckConstraint(
            "(approved_by IS NULL) = (approved_at IS NULL)", name="approved_by_someone"
        ),
    )
