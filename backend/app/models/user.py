from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import TimestampMixin, enum_column, utc_timestamp
from app.domain.enums import Role


class User(TimestampMixin, Base):
    """A member of staff who can sign in."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[Role] = mapped_column(enum_column(Role, "role"))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    failed_sign_ins: Mapped[int] = mapped_column(
        default=0, server_default="0", comment="Since the last success or lockout."
    )
    locked_until: Mapped[datetime | None] = mapped_column(utc_timestamp())

    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)


class UserSession(Base):
    """One sign-in, from which access tokens are issued until it ends."""

    __tablename__ = "user_sessions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    refresh_token_hash: Mapped[str] = mapped_column(
        String(64), unique=True, comment="SHA-256. The token itself is only in the cookie."
    )
    signed_in_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())
    last_active_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())
    signed_out_at: Mapped[datetime | None] = mapped_column(utc_timestamp())
