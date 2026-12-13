from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import enum_column, utc_timestamp
from app.domain.enums import SourceSystem


class QuarantinedRecord(Base):
    """A source record that could not be read as an event, kept exactly as received."""

    __tablename__ = "quarantined_records"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    source_system: Mapped[SourceSystem] = mapped_column(enum_column(SourceSystem, "source_system"))
    raw_payload: Mapped[str] = mapped_column(Text)
    raw_payload_sha256: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())

    __table_args__ = (
        # Every poll returns the same bad record again until it leaves the source's window.
        UniqueConstraint("source_system", "raw_payload_sha256"),
        CheckConstraint(
            "raw_payload_sha256 = encode(sha256(convert_to(raw_payload, 'UTF8')), 'hex')",
            name="raw_payload_sha256_matches",
        ),
    )
