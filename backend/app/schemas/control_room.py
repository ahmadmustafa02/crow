"""What the control room shows: the routes, the payments on them and the incident."""

from uuid import UUID

from pydantic import Field

from app.domain.enums import NoticeKind, Rail
from app.domain.types import Amount, Sha256Hex, UtcDatetime
from app.schemas.base import InputModel, ReadModel


class RouteStatus(ReadModel):
    rail: Rail
    bank: str
    is_silent: bool
    usual_seconds: float | None = Field(description="How long an answer usually takes.")
    limit_seconds: float = Field(description="After this long a payment is overdue.")
    last_answers: list[bool] = Field(
        description="Whether each of the latest payments has its answer, oldest first. "
        "Payments that are not overdue yet are left out."
    )


class MovingPayment(ReadModel):
    id: UUID
    rail: Rail
    bank: str
    amount: Amount
    sent_at: UtcDatetime
    answered_at: UtcDatetime | None


class Volume(ReadModel):
    """The payments sent in one short period."""

    starts_at: UtcDatetime
    answered: int
    waiting: int = Field(description="Overdue, and still without an answer.")
    late: int = Field(description="Answered, but after they were overdue.")


class Notice(ReadModel):
    id: UUID
    kind: NoticeKind
    content: str
    content_hash: Sha256Hex
    approved_at: UtcDatetime | None
    approved_by: str | None = Field(description="The name of who approved it.")
    recipients: int = Field(description="Customers it was sent to, or would be now.")


class IncidentStatus(ReadModel):
    id: UUID
    reference: str
    rails: list[Rail]
    banks: list[str]
    is_whole_bank: bool = Field(description="Every rail to the bank is silent.")
    is_whole_rail: bool = Field(description="Every bank on the rail is silent.")
    started_at: UtcDatetime
    noticed_at: UtcDatetime
    answering_since: UtcDatetime | None = Field(
        description="When the first answer came after the silence."
    )
    recovered_at: UtcDatetime | None
    payments: int
    waiting: int
    waiting_amount: int = Field(description="In whole rupees.")
    amount: int = Field(description="Of all its payments, in whole rupees.")
    arrived: int
    not_arrived: int = Field(description="Answered, but failed or returned.")
    complaints: int
    first_complaint_at: UtcDatetime | None
    notices: list[Notice]


class ControlRoom(ReadModel):
    now: UtcDatetime = Field(description="The server's time, which every other time refers to.")
    routes: list[RouteStatus]
    moving: list[MovingPayment]
    per_minute: int = Field(description="Payments sent in the last minute.")
    volumes: list[Volume]
    incident: IncidentStatus | None = Field(description="The one that needs attention.")
    past: list[IncidentStatus]


class ApproveNotice(InputModel):
    content_hash: Sha256Hex


class TrafficStatus(ReadModel):
    is_running: bool
    stops_at: UtcDatetime | None
    silenced: list["SilencedRoute"]


class SilencedRoute(InputModel):
    rail: Rail
    bank: str


class TrafficChange(InputModel):
    is_running: bool
    silenced: list[SilencedRoute] = Field(default=[], max_length=20)
