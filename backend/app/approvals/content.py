"""Identifying exactly what an approver approved."""

import hashlib
import json
from uuid import UUID

from app.domain.enums import ComplaintChannel


def content_hash(case_id: UUID, channel: ComplaintChannel, content: str) -> str:
    """Hash everything that decides what is sent and to whom (BR-28).

    Any difference, down to one space, gives another hash and so voids an approval.
    """
    canonical = json.dumps(
        {"case_id": str(case_id), "channel": channel.value, "content": content},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()
