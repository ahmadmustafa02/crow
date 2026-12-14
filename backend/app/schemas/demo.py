"""The live demo: a payment that goes wrong on request, and a complaint about it."""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.domain.enums import DiagnosisLabel
from app.domain.types import AccountId, Amount, UtcDatetime
from app.schemas.base import InputModel, ReadModel

MAX_AMOUNT = Decimal(1_000_000)

type DemoBank = Literal["HBL", "UBL", "MCB", "MEEZAN", "ALFALAH"]


class DemoStatus(ReadModel):
    is_enabled: bool


class DemoPaymentIn(InputModel):
    amount: Annotated[Amount, Field(ge=1, le=MAX_AMOUNT)]
    bank: DemoBank
    problem: DiagnosisLabel = Field(
        description="What goes wrong. It shapes the records and is not stored or told to Crow."
    )


class DemoPayment(ReadModel):
    payment_id: UUID
    amount: Amount
    bank: DemoBank
    paid_at: UtcDatetime
    sender_account: AccountId
    reference: str
    records: int = Field(description="How many records the payment left in the sources.")


class DemoComplaintIn(InputModel):
    payment_id: UUID
    text: str = Field(min_length=1, max_length=500)
