"""Whether agents may run right now.

TODO(Saad): stand-in for the control plane's kill switch (M6). Make ``is_paused`` read it.
"""


class AgentsPausedError(Exception):
    """Agents are switched off. The run stays at its last checkpoint and continues later."""


async def is_paused() -> bool:
    return False


async def check() -> None:
    """Call before every step of a run."""
    if await is_paused():
        raise AgentsPausedError
