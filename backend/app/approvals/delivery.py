"""Handing an approved reply to the institution's support system."""

import logging
from typing import Protocol
from uuid import UUID

from app.domain.enums import ComplaintChannel

logger = logging.getLogger(__name__)


class ReplyDelivery(Protocol):
    async def deliver(
        self, action_id: UUID, channel: ComplaintChannel, customer_reference: str, content: str
    ) -> None:
        """Send one reply.

        ``action_id`` identifies the message. If Crow stops between sending and recording
        it, the same ID is sent again, and the receiver must ignore the repeat.
        """
        ...


class MockDelivery:
    """Sends nothing. Stands in until a real support system is connected."""

    async def deliver(
        self, action_id: UUID, channel: ComplaintChannel, customer_reference: str, content: str
    ) -> None:
        logger.info("reply %s would go out by %s", action_id, channel)
