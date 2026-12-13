from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.columns import enum_column, utc_timestamp
from app.domain.enums import ActionStatus, ApprovalDecision, ComplaintChannel, RejectionReason


class DraftedAction(Base):
    """A verified reply waiting for, or past, a person's decision."""

    __tablename__ = "drafted_actions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"))
    status: Mapped[ActionStatus] = mapped_column(enum_column(ActionStatus, "action_status"))
    channel: Mapped[ComplaintChannel] = mapped_column(
        enum_column(ComplaintChannel, "complaint_channel")
    )
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    sentences: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, comment="The content sentence by sentence, with the events that prove each."
    )
    diagnosis: Mapped[dict[str, Any]] = mapped_column(
        JSONB, comment="The diagnosis the reply was written from."
    )
    grounding_rate: Mapped[Decimal] = mapped_column(Numeric(3, 2))
    payment_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        comment="Identifies what was known about the payment when the reply was drafted.",
    )
    tier_triggers: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), comment="Why a senior approval is needed. Empty for tier 1."
    )
    created_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())

    __table_args__ = (
        # BR-22: nothing that is not fully proved can even be put to an approver.
        CheckConstraint("grounding_rate = 1", name="fully_grounded"),
        CheckConstraint("content_hash ~ '^[0-9a-f]{64}$'", name="content_hash_hex"),
        CheckConstraint("payment_fingerprint ~ '^[0-9a-f]{64}$'", name="payment_fingerprint_hex"),
        Index(None, "case_id", "created_at"),
        Index(
            "uq_drafted_actions_undecided_per_case",
            "case_id",
            unique=True,
            postgresql_where=text("status IN ('awaiting_approval', 'awaiting_senior_approval')"),
        ),
    )

    @property
    def tier(self) -> int:
        return 2 if self.tier_triggers else 1


class Approval(Base):
    """One person's decision on one drafted action, bound to the content they saw."""

    __tablename__ = "approvals"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    action_id: Mapped[UUID] = mapped_column(ForeignKey("drafted_actions.id"))
    approver_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[ApprovalDecision] = mapped_column(
        enum_column(ApprovalDecision, "approval_decision")
    )
    content_hash: Mapped[str] = mapped_column(String(64))
    reason: Mapped[RejectionReason | None] = mapped_column(
        enum_column(RejectionReason, "rejection_reason")
    )
    comment: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime] = mapped_column(utc_timestamp(), server_default=func.now())

    __table_args__ = (
        # BR-8: the second approval can never come from the first approver.
        UniqueConstraint("action_id", "approver_id"),
        CheckConstraint("(decision = 'reject') = (reason IS NOT NULL)", name="reason_if_rejected"),
    )
