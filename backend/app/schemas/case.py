"""Cases: the unit of work an officer handles, opened for one or more complaints."""

from uuid import UUID

from pydantic import Field, computed_field

from app.domain.enums import CaseStatus, LinkSignal, SlaCategory
from app.domain.types import Score, UtcDatetime
from app.schemas.base import ReadModel
from app.schemas.complaint import Complaint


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
    link_score: Score | None
    closed_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def reference(self) -> str:
        return format_case_reference(self.number)


class LinkCandidate(ReadModel):
    payment_id: UUID
    score: Score
    signals: list[LinkSignal] = Field(description="The details that agreed.")


class CaseDetail(Case):
    complaints: list[Complaint]
    link_candidates: list[LinkCandidate] = Field(
        description="Payments the complaints could be about, best first."
    )


class RegisteredComplaint(ReadModel):
    complaint: Complaint
    case: Case
    is_new: bool = Field(
        description="False when this complaint had already been submitted; nothing changed."
    )
