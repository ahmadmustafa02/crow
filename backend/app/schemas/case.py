"""Cases: the unit of work an officer handles, opened for one or more complaints."""

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field, computed_field

from app.domain.enums import CaseStatus, SlaCategory
from app.domain.types import UtcDatetime
from app.schemas.base import ReadModel

LinkScore = Annotated[Decimal, Field(ge=0, le=1, max_digits=3, decimal_places=2)]


def format_case_reference(number: int) -> str:
    """Render the human-facing case reference, e.g. ``CRW-000123``."""
    return f"CRW-{number:06d}"


class Case(ReadModel):
    id: UUID
    number: int = Field(exclude=True)
    status: CaseStatus
    sla_category: SlaCategory
    received_at: UtcDatetime
    deadline_at: UtcDatetime | None
    payment_id: UUID | None
    link_score: LinkScore | None
    closed_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def reference(self) -> str:
        return format_case_reference(self.number)
