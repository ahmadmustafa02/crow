"""Audit trail as shown to reviewers and auditors."""

from typing import Any
from uuid import UUID

from pydantic import Field

from app.audit import ChainBreak
from app.domain.types import Sha256Hex, UtcDatetime
from app.schemas.base import ReadModel


class AuditRecord(ReadModel):
    seq: int
    occurred_at: UtcDatetime
    actor: str
    action: str
    case_id: UUID | None
    detail: dict[str, Any]
    prev_hash: Sha256Hex
    hash: Sha256Hex


class AuditVerification(ReadModel):
    is_valid: bool
    entries_checked: int
    head_hash: Sha256Hex = Field(description="Hash of the last entry that verified.")
    broken_seq: int | None = Field(description="Sequence number of the first broken entry.")
    reason: ChainBreak | None
