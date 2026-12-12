"""Constrained value types reused across schemas.

Each alias carries its own validation, so a field declared as ``Rrn`` is checked the
same way wherever it appears.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BeforeValidator, Field, StringConstraints

_EARLIEST_YEAR = 2000
_LATEST_YEAR = 2099


def _to_utc(value: datetime) -> datetime:
    # Years near the limits of ``datetime`` overflow as soon as anything is added to them.
    if not _EARLIEST_YEAR <= value.year <= _LATEST_YEAR:
        raise ValueError(f"year must be between {_EARLIEST_YEAR} and {_LATEST_YEAR}")
    return value.astimezone(UTC)


def _normalise_identifier(value: object) -> object:
    # Runs before the pattern check, which pydantic applies ahead of its own
    # strip/upper transformations.
    return value.strip().upper() if isinstance(value, str) else value


UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]
"""A timezone-aware datetime, normalised to UTC. Naive datetimes are rejected,
and so are years outside 2000 to 2099."""

Amount = Annotated[Decimal, Field(gt=0, max_digits=15, decimal_places=2)]
"""A positive PKR amount with at most two decimal places."""

Score = Annotated[Decimal, Field(ge=0, le=1, max_digits=3, decimal_places=2)]
"""A match score between 0 and 1, as used by correlation and complaint linking."""

Rrn = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{12}$")]
"""Retrieval Reference Number: 12 alphanumeric characters (ISO 8583 field 37)."""

Stan = Annotated[str, StringConstraints(pattern=r"^\d{6}$")]
"""System Trace Audit Number: 6 digits (ISO 8583 field 11)."""

EndToEndId = Annotated[str, StringConstraints(min_length=1, max_length=35)]
"""Raast end-to-end identifier (ISO 20022 ``EndToEndId``, at most 35 characters)."""

AccountId = Annotated[
    str,
    BeforeValidator(_normalise_identifier),
    StringConstraints(pattern=r"^[A-Z0-9]{4,34}$"),
]
"""An account number, wallet number or IBAN, without spaces."""

InstitutionCode = Annotated[
    str,
    BeforeValidator(_normalise_identifier),
    StringConstraints(pattern=r"^[A-Z0-9_]{2,32}$"),
]
"""Short code identifying a bank, wallet or EMI, for example ``HBL`` or ``JAZZCASH``."""

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
"""Lowercase hexadecimal SHA-256 digest."""
