"""A payment: the timeline that correlation builds from one or more events."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from app.domain.enums import PaymentState, Rail
from app.domain.types import AccountId, Amount, EndToEndId, InstitutionCode, Rrn, Stan, UtcDatetime
from app.schemas.base import ReadModel
from app.schemas.event import TimelineStep


class Payment(ReadModel):
    id: UUID
    rail: Rail
    state: PaymentState
    amount: Amount
    currency: Literal["PKR"]
    sender_account: AccountId
    sender_institution: InstitutionCode
    beneficiary_account: AccountId | None
    beneficiary_institution: InstitutionCode | None
    rrn: Rrn | None
    stan: Stan | None
    end_to_end_id: EndToEndId | None
    is_stuck: bool
    is_duplicate: bool
    has_amount_mismatch: bool
    has_anomaly: bool
    outcome_due_at: UtcDatetime | None
    first_event_at: UtcDatetime
    last_event_at: UtcDatetime
    created_at: UtcDatetime
    updated_at: UtcDatetime


class PaymentTimeline(ReadModel):
    payment: Payment
    steps: list[TimelineStep] = Field(description="Every event, ordered by source time.")
