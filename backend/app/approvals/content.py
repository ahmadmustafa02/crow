"""Identifying exactly what an approver approved, and what it was based on."""

import hashlib
import json
from collections.abc import Iterable
from uuid import UUID

from app.domain.enums import ComplaintChannel
from app.models import Event, Payment


def content_hash(case_id: UUID, channel: ComplaintChannel, content: str) -> str:
    """Hash everything that decides what is sent and to whom (BR-28).

    Any difference, down to one space, gives another hash and so voids an approval.
    """
    return _hash({"case_id": str(case_id), "channel": channel.value, "content": content})


def payment_fingerprint(payment: Payment, events: Iterable[Event]) -> str:
    """Hash everything a reply is drafted from, to notice when it changes.

    Stored events never change, so their IDs are enough. A duplicate is found through an
    event of another payment, so that flag is needed as well. Being stuck is not: it follows
    from these events and the clock.
    """
    return _hash(
        {
            "payment_id": str(payment.id),
            "event_ids": sorted(str(event.id) for event in events),
            "is_duplicate": payment.is_duplicate,
        }
    )


def _hash(fields: dict[str, object]) -> str:
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()
