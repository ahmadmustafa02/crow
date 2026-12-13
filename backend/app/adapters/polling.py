"""Moving records from a source into correlation."""

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import batched

from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import audit
from app.adapters.base import SourceAdapter
from app.correlation.ingest import ingest
from app.domain.enums import SourceSystem
from app.models import QuarantinedRecord
from app.schemas import EventIn

logger = logging.getLogger(__name__)

# Sources publish some records late and their clocks differ from ours, so each poll
# reaches back over the last one. Ingest ignores whatever it has already stored.
POLL_OVERLAP = timedelta(minutes=10)

# Bounds how long one transaction holds its locks and the audit chain.
_BATCH_SIZE = 200


@dataclass(frozen=True, slots=True)
class Rejected:
    raw: str
    reason: str


class Poller:
    """Polls one source, remembering how far it has read.

    The position is kept in memory only. After a restart the source is read from the
    beginning again, which is slower but cannot lose a record.
    """

    def __init__(
        self, adapter: SourceAdapter, sessionmaker: async_sessionmaker[AsyncSession]
    ) -> None:
        self._adapter = adapter
        self._sessionmaker = sessionmaker
        self._since: datetime | None = None

    async def poll(self) -> None:
        started_at = datetime.now(UTC)
        records = await self._adapter.fetch(self._since)
        events, rejected = normalise_all(self._adapter, records)
        for batch in batched(events, _BATCH_SIZE):
            async with self._sessionmaker.begin() as session:
                await ingest(session, batch)
        for record in rejected:
            async with self._sessionmaker.begin() as session:
                await quarantine(session, self._adapter.source_system, record)
        # Only now: if anything above failed, the next poll asks for the same records.
        self._since = started_at - POLL_OVERLAP


def normalise_all(
    adapter: SourceAdapter, records: Sequence[str]
) -> tuple[list[EventIn], list[Rejected]]:
    """Normalise every record, setting aside those that cannot be read."""
    events = []
    rejected = []
    for raw in records:
        try:
            events.append(adapter.normalise(raw))
        except ValidationError as error:
            rejected.append(Rejected(raw, _describe(error)))
    return events, rejected


async def quarantine(session: AsyncSession, source: SourceSystem, record: Rejected) -> None:
    """Keep an unreadable record for a person to look at. Repeats change nothing."""
    digest = hashlib.sha256(record.raw.encode()).hexdigest()
    stored_id = await session.scalar(
        insert(QuarantinedRecord)
        .values(
            source_system=source,
            raw_payload=record.raw,
            raw_payload_sha256=digest,
            reason=record.reason,
        )
        .on_conflict_do_nothing()
        .returning(QuarantinedRecord.id)
    )
    if stored_id is None:
        return
    logger.warning("quarantined a record from %s: %s", source, record.reason)
    await audit.write(
        session,
        actor="system:adapters",
        action="record.quarantined",
        detail={
            "record_id": stored_id,
            "source_system": source,
            "raw_payload_sha256": digest,
            "reason": record.reason,
        },
    )


def _describe(error: ValidationError) -> str:
    """Name the fields at fault without quoting their values, which may be personal data."""
    return "; ".join(
        f"{'.'.join(str(part) for part in item['loc']) or 'record'}: {item['type']}"
        for item in error.errors(include_input=False, include_context=False, include_url=False)
    )
