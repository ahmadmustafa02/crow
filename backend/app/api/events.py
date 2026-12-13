"""Event ingest, used by the adapters and the simulator."""

from typing import Annotated

from fastapi import APIRouter, Body, Response, status

from app.correlation.ingest import ingest
from app.db.session import SessionDep
from app.schemas import EventIn, IngestedEvent

# Bounds how long one request can hold its locks.
MAX_BATCH_SIZE = 200

router = APIRouter(prefix="/events", tags=["events"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={status.HTTP_200_OK: {"model": IngestedEvent, "description": "Already stored"}},
)
async def ingest_event(event_in: EventIn, response: Response, session: SessionDep) -> IngestedEvent:
    """Store one event and correlate it. Safe to retry: a redelivery changes nothing."""
    [result] = await ingest(session, [event_in])
    if not result.is_new:
        response.status_code = status.HTTP_200_OK
    return IngestedEvent.model_validate(result)


@router.post("/batch")
async def ingest_batch(
    events_in: Annotated[list[EventIn], Body(min_length=1, max_length=MAX_BATCH_SIZE)],
    session: SessionDep,
) -> list[IngestedEvent]:
    """Store several events in order, all or nothing. Safe to retry as a whole."""
    return [IngestedEvent.model_validate(result) for result in await ingest(session, events_in)]
