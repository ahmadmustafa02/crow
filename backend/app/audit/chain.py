"""Canonical serialisation and hashing for the audit chain.

``hash = SHA-256(prev_hash || canonical_json(entry))``, where the first entry's
``prev_hash`` is :data:`GENESIS_HASH`. Editing, removing or reordering any entry
changes every hash after it.

The canonical form must be reproducible from the row as read back from PostgreSQL,
not only from the values the writer held in memory. Two rules guarantee that:

* ``detail`` is normalised to JSON-native values before it is stored, so what is
  hashed is exactly what is stored.
* Non-integer numbers are stored as strings. JSONB may print a float differently from
  Python (``1e20`` comes back as ``100000000000000000000``), which would change the hash.
"""

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel

GENESIS_HASH = "0" * 64

type JsonValue = bool | int | str | list[JsonValue] | dict[str, JsonValue] | None


@dataclass(frozen=True, slots=True)
class ChainedFields:
    """The fields of an audit entry that its hash covers."""

    occurred_at: datetime
    actor: str
    action: str
    case_id: UUID | None
    detail: Mapping[str, JsonValue]


def normalise_detail(detail: Mapping[str, Any]) -> dict[str, JsonValue]:
    """Convert ``detail`` to JSON-native values that survive a JSONB round trip unchanged.

    Raises ``TypeError`` for values with no stable JSON form, and ``ValueError`` for
    naive datetimes and non-finite floats.
    """
    return _normalise_mapping(detail)


def canonical_json(fields: ChainedFields) -> str:
    document = {
        "occurred_at": _format_datetime(fields.occurred_at),
        "actor": fields.actor,
        "action": fields.action,
        "case_id": str(fields.case_id) if fields.case_id is not None else None,
        "detail": fields.detail,
    }
    return json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def compute_hash(prev_hash: str, fields: ChainedFields) -> str:
    return hashlib.sha256((prev_hash + canonical_json(fields)).encode("utf-8")).hexdigest()


def _format_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("audit timestamps must be timezone-aware")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _normalise(value: Any) -> JsonValue:  # noqa: PLR0911  One branch per supported type.
    match value:
        # Before the primitive cases: StrEnum and IntEnum members are also str and int.
        case Enum():
            return _normalise(value.value)
        case None | bool() | int() | str():
            return value
        case float():
            if not math.isfinite(value):
                raise ValueError("audit detail cannot contain NaN or infinity")
            return repr(value)
        case Decimal() | UUID():
            return str(value)
        case datetime():
            return _format_datetime(value)
        case date():
            return value.isoformat()
        case BaseModel():
            return _normalise(value.model_dump(mode="json"))
        case Mapping():
            return _normalise_mapping(value)
        case list() | tuple():
            return [_normalise(item) for item in value]
        case _:
            raise TypeError(f"{type(value).__name__} is not allowed in audit detail")


def _normalise_mapping(value: Mapping[Any, Any]) -> dict[str, JsonValue]:
    normalised: dict[str, JsonValue] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise TypeError(f"audit detail keys must be strings, got {type(key).__name__}")
        normalised[key] = _normalise(item)
    return normalised
