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


class DemoMessageIn(InputModel):
    text: str = Field(min_length=1, max_length=500)


class DemoPhone(ReadModel):
    """A phone that plays the customer, as the officer's screen sees it."""

    code: str
    is_open: bool = Field(description="Whether a phone has opened the code.")
    payment: DemoPayment | None
    problem: DiagnosisLabel | None
    text: str | None
    case_id: UUID | None


class DemoChat(ReadModel):
    """What the customer sees. It names neither the case nor the finding."""

    payment: DemoPayment | None
    text: str | None
    reply: str | None = Field(description="The approved reply, once it has been sent.")
