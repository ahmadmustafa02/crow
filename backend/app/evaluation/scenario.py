"""One complaint with its known answer, as the payment simulator describes it."""

from collections.abc import Iterator
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import Field, ValidationError, model_validator

from app.schemas import ComplaintIn, EventIn
from app.schemas.base import InputModel
from app.schemas.diagnosis import Labels


class Noise(StrEnum):
    CLEAN = "clean"
    NOISY = "noisy"
    """Details are missing, shortened or wrong."""
    AMBIGUOUS = "ambiguous"
    """Two payments fit the complaint."""


class Language(StrEnum):
    ENGLISH = "english"
    URDU = "urdu"
    ROMAN_URDU = "roman_urdu"


class Scenario(InputModel):
    """Everything the sources and the customer report about one incident, and the truth."""

    events: tuple[EventIn, ...] = Field(min_length=1)
    complaint: ComplaintIn
    payment_event_id: str = Field(
        description="The source_event_id of an event of the payment the complaint is about."
    )
    labels: Labels = Field(description="What really went wrong with that payment.")
    noise: Noise
    language: Language

    @model_validator(mode="after")
    def _knows_its_payment(self) -> Self:
        if all(event.source_event_id != self.payment_event_id for event in self.events):
            raise ValueError("payment_event_id is not one of the events")
        return self


def read_scenarios(path: Path) -> Iterator[Scenario]:
    """Read a file with one scenario as JSON on each line."""
    with path.open(encoding="utf-8") as lines:
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                yield Scenario.model_validate_json(line)
            except ValidationError as error:
                raise ValueError(f"{path}, line {number}: {error}") from error
