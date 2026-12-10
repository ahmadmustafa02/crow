from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import TimestampMixin, enum_column, utc_timestamp
from app.domain.enums import CaseStatus, SlaCategory


class Case(TimestampMixin, Base):
    """The unit of work an officer handles. One or more complaints attach to a case."""

    __tablename__ = "cases"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    number: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    status: Mapped[CaseStatus] = mapped_column(
        enum_column(CaseStatus, "case_status"),
        default=CaseStatus.NEW,
        server_default=CaseStatus.NEW.value,
    )
    sla_category: Mapped[SlaCategory] = mapped_column(enum_column(SlaCategory, "sla_category"))
    received_at: Mapped[datetime] = mapped_column(
        utc_timestamp(), comment="When the first complaint was received; starts the SLA clock."
    )
    deadline_at: Mapped[datetime | None] = mapped_column(utc_timestamp())
    payment_id: Mapped[UUID | None] = mapped_column(ForeignKey("payments.id"))
    link_score: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    closed_at: Mapped[datetime | None] = mapped_column(utc_timestamp())

    __table_args__ = (
        CheckConstraint("link_score BETWEEN 0 AND 1", name="link_score_range"),
        CheckConstraint(
            "(link_score IS NULL) OR (payment_id IS NOT NULL)", name="link_score_needs_payment"
        ),
        Index(None, "status"),
        Index(None, "deadline_at"),
        Index(None, "payment_id"),
    )
