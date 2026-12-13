from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Index, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import utc_timestamp


class EvidencePack(Base):
    """An exported PDF, kept as it was handed out so that its hash can be checked later."""

    __tablename__ = "evidence_packs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())
    sha256: Mapped[str] = mapped_column(String(64))
    # Deferred, so that listing packs does not load the files.
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)

    __table_args__ = (
        CheckConstraint("sha256 = encode(sha256(content), 'hex')", name="sha256_matches"),
        Index(None, "case_id", "created_at"),
    )
