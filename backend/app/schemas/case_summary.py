from uuid import UUID

from pydantic import Field

from app.board.deadlines import SlaBand
from app.domain.enums import CaseStatus, ComplaintChannel, DiagnosisLabel, Rail, SlaCategory
from app.domain.types import Amount, InstitutionCode, UtcDatetime
from app.schemas.base import ReadModel


class CaseSummary(ReadModel):
    id: UUID
    reference: str
    status: CaseStatus
    customer_reference: str
    channel: ComplaintChannel
    amount: Amount | None
    rail: Rail | None = Field(description="Null until the case is linked to a payment.")
    sender_institution: InstitutionCode | None
    beneficiary_institution: InstitutionCode | None
    labels: list[DiagnosisLabel] = Field(description="Empty until a reply has been drafted.")
    tier: int | None
    sla_category: SlaCategory
    received_at: UtcDatetime
    closed_at: UtcDatetime | None
    deadline_at: UtcDatetime
    sla_band: SlaBand
    remaining_seconds: int = Field(
        description="Working time to the deadline. Negative once it has passed."
    )
