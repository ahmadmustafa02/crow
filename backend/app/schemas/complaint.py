"""Customer complaints as received from the institution's intake systems."""

from datetime import date
from typing import Self
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.domain.enums import ComplaintChannel, SlaCategory
from app.domain.types import AccountId, Amount, InstitutionCode, UtcDatetime
from app.schemas.base import InputModel, ReadModel, reject_future


class _ComplaintFields(InputModel):
    external_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="The intake system's identifier. Resubmitting the same value returns "
        "the existing complaint instead of creating a new one.",
    )
    customer_reference: str = Field(min_length=1, max_length=64)
    channel: ComplaintChannel
    received_at: UtcDatetime
    sla_category: SlaCategory
    text: str = Field(min_length=1, max_length=5000)

    # Details the customer may state. Any of them can be missing; linking scores only
    # the ones present.
    amount: Amount | None = None
    transaction_at: UtcDatetime | None = Field(
        default=None, description="Set when the customer states a time, not only a day."
    )
    transaction_date: date | None = Field(
        default=None, description="Set when the customer states only the day (Pakistan time)."
    )
    sender_account: AccountId | None = None
    beneficiary_account: AccountId | None = None
    counterparty_institution: InstitutionCode | None = None
    reference: str | None = Field(
        default=None,
        max_length=64,
        description="Any transaction reference the customer quotes (RRN, STAN, receipt).",
    )


class ComplaintIn(_ComplaintFields):
    _not_in_future = field_validator("received_at", "transaction_at")(reject_future)

    @model_validator(mode="after")
    def _one_transaction_time(self) -> Self:
        if self.transaction_at is not None and self.transaction_date is not None:
            raise ValueError("give transaction_at or transaction_date, not both")
        return self


class Complaint(_ComplaintFields, ReadModel):
    id: UUID
    case_id: UUID
    created_at: UtcDatetime
