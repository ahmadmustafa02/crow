"""Drafted replies and the decisions on them."""

from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from app.domain.enums import (
    ActionStatus,
    ApprovalDecision,
    ComplaintChannel,
    RejectionReason,
    TierTrigger,
)
from app.domain.types import Score, Sha256Hex, UtcDatetime
from app.schemas.base import InputModel, ReadModel
from app.schemas.diagnosis import Diagnosis
from app.schemas.draft import Sentence


class Decision(ReadModel):
    approver_id: UUID
    approver_name: str
    decision: ApprovalDecision
    reason: RejectionReason | None
    comment: str | None
    decided_at: UtcDatetime


class DraftedReply(ReadModel):
    id: UUID
    case_id: UUID
    status: ActionStatus
    channel: ComplaintChannel
    content: str
    content_hash: Sha256Hex = Field(description="Send it back to approve or reject this text.")
    sentences: list[Sentence]
    diagnosis: Diagnosis
    grounding_rate: Score
    tier: int
    tier_triggers: list[TierTrigger]
    created_at: UtcDatetime
    decisions: list[Decision] = Field(description="Oldest first.")


class ApproveReply(InputModel):
    content_hash: Sha256Hex


class RejectReply(InputModel):
    content_hash: Sha256Hex
    reason: RejectionReason
    comment: Annotated[str, StringConstraints(max_length=1000)] | None = None
