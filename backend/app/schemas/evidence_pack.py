from uuid import UUID

from pydantic import Field

from app.domain.types import Sha256Hex, UtcDatetime
from app.schemas.base import ReadModel


class EvidencePack(ReadModel):
    id: UUID
    case_id: UUID
    created_at: UtcDatetime
    created_by: UUID
    created_by_name: str
    sha256: Sha256Hex = Field(description="Of the downloaded file. Also in the audit log.")
    is_redacted: bool = True
    is_signed: bool = False
