from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import DiagnosisLabel
from app.domain.types import Score
from app.schemas.base import ReadModel


class BaselineDiagnosis(ReadModel):
    """What fixed rules alone conclude, for comparison with the investigator."""

    label: DiagnosisLabel | None = Field(
        description="Null while the payment is still within its normal processing time."
    )
    event_ids: list[UUID] = Field(description="The events the label rests on.")


class Diagnosis(BaseModel):
    """What went wrong with a payment, and the events that show it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    labels: tuple[DiagnosisLabel, ...] = Field(min_length=1)
    confidence: Score
    event_ids: tuple[UUID, ...]
    source: str = Field(description="What produced it: a model, or the rule baseline.")
