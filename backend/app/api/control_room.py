"""The control room: how payments to other banks are doing, and what to tell customers."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.api.current_user import CurrentUserDep
from app.db.session import SessionDep
from app.monitoring import incidents
from app.monitoring.control_room import read_control_room
from app.schemas.control_room import ApproveNotice, ControlRoom

router = APIRouter(prefix="/control-room", tags=["control room"])


@router.get("")
async def get_control_room(session: SessionDep) -> ControlRoom:
    """Return every route, the payments on them and the current incident."""
    return await read_control_room(session, datetime.now(UTC))


@router.post(
    "/messages/{message_id}/approve",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Message not found"},
        status.HTTP_409_CONFLICT: {"description": "Changed, already approved or too late"},
    },
)
async def approve_message(
    message_id: UUID, body: ApproveNotice, user: CurrentUserDep, session: SessionDep
) -> ControlRoom:
    """Approve exactly the text that was shown, for every customer of the incident."""
    try:
        await incidents.approve(session, message_id, user.id, body.content_hash)
    except incidents.NoticeNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(error)) from error
    except incidents.NoticeRefusedError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from error
    return await read_control_room(session, datetime.now(UTC))
