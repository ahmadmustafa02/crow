"""The port every payment source is read through.

Adding a source means adding one adapter and registering it in
:mod:`app.adapters.registry`. Correlation only ever sees :class:`EventIn`.
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, field_validator
from pydantic.alias_generators import to_camel

from app.domain.enums import EventType, SourceSystem
from app.schemas import EventIn


class SourceAdapter(ABC):
    source_system: ClassVar[SourceSystem]

    @abstractmethod
    async def fetch(self, since: datetime | None) -> list[str]:
        """Return the text of each record from ``since`` on, exactly as the source sent it.

        ``None`` asks for everything the source still has.
        """

    @abstractmethod
    def normalise(self, raw: str) -> EventIn:
        """Convert one record to the canonical event.

        Raises ``pydantic.ValidationError`` if a mandatory field is missing or any field
        is malformed. Values are never guessed.
        """


class SourceRecord(BaseModel):
    """Base for the record formats, which all use camelCase JSON."""

    model_config = ConfigDict(alias_generator=to_camel, frozen=True)

    @field_validator("*", mode="before")
    @classmethod
    def _blank_is_missing(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


def event_id(record_id: str, event_type: EventType) -> str:
    """Identify an event within its source.

    A source may report several steps of a transfer under one record ID, so the type is
    part of the identity. Without it the second step would look like a redelivery.
    """
    return f"{record_id}:{event_type}"
