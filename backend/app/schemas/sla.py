from pydantic import Field

from app.domain.enums import SlaCategory
from app.domain.types import UtcDatetime
from app.schemas.base import ReadModel
from app.sla.deadlines import SlaBand


class SlaStatus(ReadModel):
    sla_category: SlaCategory
    received_at: UtcDatetime = Field(description="When the clock started.")
    deadline_at: UtcDatetime
    band: SlaBand
    remaining_seconds: int = Field(
        description="Working time to the deadline. Negative once it has passed. A closed "
        "case keeps the value it was closed with."
    )
