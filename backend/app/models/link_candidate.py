from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LinkCandidate(Base):
    """A payment that a case's complaints might be about, with the evidence for it."""

    __tablename__ = "link_candidates"

    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    payment_id: Mapped[UUID] = mapped_column(ForeignKey("payments.id"), primary_key=True)
    score: Mapped[Decimal] = mapped_column(Numeric(3, 2))
    signals: Mapped[list[str]] = mapped_column(ARRAY(String(16)))

    __table_args__ = (
        CheckConstraint("score BETWEEN 0 AND 1", name="score_range"),
        Index(None, "payment_id"),
    )
