from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, field_validator

# Tolerates small clock differences between the submitting system and Crow.
MAX_CLOCK_SKEW = timedelta(minutes=5)


def reject_future(value: datetime | None) -> datetime | None:
    if value is not None and value > datetime.now(UTC) + MAX_CLOCK_SKEW:
        raise ValueError("must not be in the future")
    return value


class InputModel(BaseModel):
    """Base for payloads received from outside the service. Unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def _without_nul(cls, value: object) -> object:
        # PostgreSQL text cannot hold NUL, so reject it here instead of failing the write.
        if isinstance(value, str) and "\0" in value:
            raise ValueError("must not contain NUL characters")
        return value


class ReadModel(BaseModel):
    """Base for payloads the service returns, built from ORM objects."""

    model_config = ConfigDict(from_attributes=True, frozen=True)
