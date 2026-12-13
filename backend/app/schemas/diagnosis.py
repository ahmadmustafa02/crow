from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.domain.enums import DiagnosisLabel
from app.domain.types import Score
from app.schemas.base import ReadModel


def _can_apply_together(labels: tuple[DiagnosisLabel, ...]) -> tuple[DiagnosisLabel, ...]:
    if len(set(labels)) < len(labels):
        raise ValueError("name each label once")
    if DiagnosisLabel.NO_FAULT in labels and len(labels) > 1:
        raise ValueError("no_fault cannot be combined with another label")
    return labels


Labels = Annotated[
    tuple[DiagnosisLabel, ...], Field(min_length=1), AfterValidator(_can_apply_together)
]
"""Everything that went wrong with one payment, or ``no_fault`` alone (BR-20)."""


class BaselineDiagnosis(ReadModel):
    """What fixed rules alone conclude, for comparison with the investigator."""

    label: DiagnosisLabel | None = Field(
        description="Null while the payment is still within its normal processing time."
    )
    event_ids: list[UUID] = Field(description="The events the label rests on.")


class Diagnosis(BaseModel):
    """What went wrong with a payment, and the events that show it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    labels: Labels
    confidence: Score
    event_ids: tuple[UUID, ...]
    source: str = Field(description="What produced it: a model, or the rule baseline.")
