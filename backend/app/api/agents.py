"""The agents' stop switch (BR-29)."""

from fastapi import APIRouter, HTTPException, status
from pydantic import Field

from app import audit
from app.agents import control
from app.api.current_user import CurrentUserDep
from app.db.session import SessionDep
from app.domain.types import UtcDatetime
from app.schemas.base import InputModel, ReadModel

router = APIRouter(prefix="/agents", tags=["agents"])

_UNAVAILABLE: dict[int | str, dict[str, str]] = {
    status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "The switch is unreachable"}
}


class SwitchChange(InputModel):
    reason: str = Field(min_length=3, max_length=500)


class AgentStatus(ReadModel):
    is_paused: bool
    changed_by: str | None = Field(description="Who last flipped the switch.")
    reason: str | None
    changed_at: UtcDatetime | None


@router.get("/status")
async def get_status() -> AgentStatus:
    """Say whether agents are running, for the banner on every screen."""
    return _describe(await control.read_switch())


@router.post("/pause", responses=_UNAVAILABLE)
async def pause(change: SwitchChange, user: CurrentUserDep, session: SessionDep) -> AgentStatus:
    """Stop every agent run at its next step. Runs keep their progress."""
    return await _flip(session, user_id=str(user.id), is_paused=True, reason=change.reason)


@router.post("/resume", responses=_UNAVAILABLE)
async def resume(change: SwitchChange, user: CurrentUserDep, session: SessionDep) -> AgentStatus:
    """Let agent runs continue from where they stopped."""
    return await _flip(session, user_id=str(user.id), is_paused=False, reason=change.reason)


async def _flip(session: SessionDep, *, user_id: str, is_paused: bool, reason: str) -> AgentStatus:
    actor = f"user:{user_id}"
    # The audit entry comes first: if it cannot be written, the switch is not touched.
    await audit.write(
        session,
        actor=actor,
        action="agents.paused" if is_paused else "agents.resumed",
        detail={"reason": reason},
    )
    try:
        switch = await control.flip(is_paused=is_paused, changed_by=actor, reason=reason)
    except control.SwitchUnavailableError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    return _describe(switch)


def _describe(switch: control.Switch) -> AgentStatus:
    return AgentStatus(
        is_paused=switch.is_paused,
        changed_by=switch.changed_by,
        reason=switch.reason,
        changed_at=switch.changed_at,
    )
