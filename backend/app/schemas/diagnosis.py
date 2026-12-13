from uuid import UUID

from pydantic import Field

from app.domain.enums import DiagnosisLabel
from app.schemas.base import ReadModel


class BaselineDiagnosis(ReadModel):
    """What fixed rules alone conclude, for comparison with the investigator."""

    label: DiagnosisLabel | None = Field(
        description="Null while the payment is still within its normal processing time."
    )
    event_ids: list[UUID] = Field(description="The events the label rests on.")
