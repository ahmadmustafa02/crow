"""Whether agents may run right now, and how fast they may draft (M6).

The stop switch is a Redis hash, so every process sees a change at once (BR-29). Runs check
it before every step; a stopped run stays at its last checkpoint and continues from there.
"""

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

# BR-51.
DRAFTS_PER_MINUTE = 30

_SWITCH = "crow:agents:switch"
_DRAFTS = "crow:agents:drafts:{minute}"

_redis: Redis | None = None


class AgentsPausedError(Exception):
    """Agents are switched off. The run stays at its last checkpoint and continues later."""


class DraftLimitError(AgentsPausedError):
    """Enough replies were drafted this minute. The run waits its turn (BR-51)."""


class SwitchUnavailableError(Exception):
    """The switch cannot be read or changed."""


@dataclass(frozen=True, slots=True)
class Switch:
    is_paused: bool
    changed_by: str | None = None
    reason: str | None = None
    changed_at: datetime | None = None


def use(client: Redis | None) -> None:
    """Set where the switch is kept. Without one, agents always run (development only)."""
    global _redis  # noqa: PLW0603
    _redis = client


async def read_switch() -> Switch:
    if _redis is None:
        return Switch(is_paused=False)
    try:
        stored = await _redis.hgetall(_SWITCH)
    except RedisError:
        # A switch nobody can read must not let agents run.
        logger.exception("cannot read the agent switch; agents stay paused")
        return Switch(is_paused=True, reason="the switch cannot be read")
    if not stored:
        return Switch(is_paused=False)
    values = {_text(key): _text(value) for key, value in stored.items()}
    return Switch(
        is_paused=values["paused"] == "1",
        changed_by=values["changed_by"],
        reason=values["reason"],
        changed_at=datetime.fromisoformat(values["changed_at"]),
    )


async def flip(*, is_paused: bool, changed_by: str, reason: str) -> Switch:
    """Pause or resume every agent."""
    if _redis is None:
        raise SwitchUnavailableError("no Redis is configured")
    changed_at = datetime.now(UTC)
    try:
        await _redis.hset(
            _SWITCH,
            mapping={
                "paused": "1" if is_paused else "0",
                "changed_by": changed_by,
                "reason": reason,
                "changed_at": changed_at.isoformat(),
            },
        )
    except RedisError as error:
        raise SwitchUnavailableError(str(error)) from error
    return Switch(is_paused, changed_by, reason, changed_at)


async def is_paused() -> bool:
    return (await read_switch()).is_paused


async def check() -> None:
    """Call before every step of a run."""
    if await is_paused():
        raise AgentsPausedError


async def take_draft_slot() -> None:
    """Count one drafted reply, or raise if this minute's are used up.

    Cases are run oldest first and a pass stops at the first refusal, so held work goes out
    in order once the next minute starts.
    """
    if _redis is None:
        return
    key = _DRAFTS.format(minute=int(time.time() // 60))
    try:
        count: int = await _redis.incr(key)
        if count == 1:
            await _redis.expire(key, 120)
    except RedisError as error:
        raise AgentsPausedError("the draft limit cannot be read") from error
    if count > DRAFTS_PER_MINUTE:
        raise DraftLimitError


def _text(value: bytes | str) -> str:
    return value.decode() if isinstance(value, bytes) else value
