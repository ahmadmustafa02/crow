"""Declarative base shared by every ORM model."""

from typing import Any

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, declared_attr

# Deterministic constraint names keep Alembic autogenerate diffs stable and make
# migration errors point at a recognisable constraint.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(AsyncAttrs, DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, Any]:
        # Fetch server-generated values (timestamps, identities, defaults) with RETURNING
        # on INSERT and UPDATE. Async sessions cannot lazy-load, so an expired
        # server-generated column would otherwise raise when read after a flush.
        # A model that defines its own __mapper_args__ must keep this setting.
        return {"eager_defaults": True}
