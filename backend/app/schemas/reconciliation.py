"""What the missing money page shows: one day's check, and what does not agree."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.domain.enums import DifferenceKind, Rail
from app.domain.types import Sha256Hex, UtcDatetime
from app.schemas.base import InputModel, ReadModel

# Room for 50,000 payments.
MAX_FILE_CHARACTERS = 5_000_000


class SettlementFileIn(InputModel):
    file_name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=MAX_FILE_CHARACTERS)


class SettlementFileOut(ReadModel):
    file_name: str
    content: str


class FileDifference(ReadModel):
    id: UUID
    position: int = Field(description="Its place among the compared payments, from 0.")
    kind: DifferenceKind
    reference: str
    bank: str
    sent_at: UtcDatetime
    our_amount: Decimal | None
    file_amount: Decimal | None
    gap: Decimal = Field(description="The money that is off.")
    claimed_in: str | None = Field(description="The check whose claim reported it.")
    case_id: UUID | None = Field(description="The case of a complaint about this payment.")


class CheckSummary(ReadModel):
    id: UUID
    reference: str
    rail: Rail
    day: date
    checked_at: UtcDatetime
    payments: int
    agreed: int


class Check(CheckSummary):
    file_name: str
    checked_by: str
    amount: Decimal = Field(description="Of the day's payments that arrived.")
    gap: Decimal = Field(description="The money that is off.")
    differences: list[FileDifference]
    claim: str | None
    claim_hash: Sha256Hex | None
    claimed_at: UtcDatetime | None
    claimed_by: str | None


class ApproveClaim(InputModel):
    claim_hash: Sha256Hex
