from pydantic import BaseModel, ConfigDict


class InputModel(BaseModel):
    """Base for payloads received from outside the service. Unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ReadModel(BaseModel):
    """Base for payloads the service returns, built from ORM objects."""

    model_config = ConfigDict(from_attributes=True, frozen=True)
