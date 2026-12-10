"""Column helpers that keep type choices consistent across models."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, func
from sqlalchemy.orm import Mapped, mapped_column


def enum_column[E: StrEnum](enum_cls: type[E], name: str) -> Enum:
    """Store a ``StrEnum`` as text guarded by a CHECK constraint.

    Native PostgreSQL enum types cannot drop or rename values inside a transaction,
    which makes migrations awkward; a CHECK constraint gives the same guarantee.
    """
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


def utc_timestamp() -> DateTime:
    return DateTime(timezone=True)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        utc_timestamp(), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        utc_timestamp(), server_default=func.now(), onupdate=func.now(), nullable=False
    )
