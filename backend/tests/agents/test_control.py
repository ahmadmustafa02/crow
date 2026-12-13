import asyncio
import time
from typing import TYPE_CHECKING

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from redis.asyncio import Redis

from app.agents import control
from app.agents.graph import RunState, _controlled

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

PAUSE_FOR = 5


async def test_agents_run_without_a_switch() -> None:
    assert await control.is_paused() is False
    await control.take_draft_slot()


async def test_unreadable_switch_keeps_agents_paused() -> None:
    control.use(Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2))
    try:
        assert await control.is_paused() is True
    finally:
        control.use(None)


async def test_switch_remembers_who_flipped_it_and_why(redis: Redis) -> None:
    await control.flip(is_paused=True, changed_by="user:ana", reason="model misbehaving")

    switch = await control.read_switch()
    assert switch.is_paused is True
    assert (switch.changed_by, switch.reason) == ("user:ana", "model misbehaving")
    with pytest.raises(control.AgentsPausedError):
        await control.check()

    await control.flip(is_paused=False, changed_by="user:sam", reason="fixed")
    await control.check()


async def test_drafts_over_the_limit_wait(redis: Redis) -> None:
    if time.time() % 60 > 55:  # The window could roll over halfway through.
        await asyncio.sleep(6)
    for _ in range(control.DRAFTS_PER_MINUTE):
        await control.take_draft_slot()

    with pytest.raises(control.DraftLimitError):
        await control.take_draft_slot()


async def test_paused_run_holds_still_then_finishes(redis: Redis) -> None:
    ran: list[str] = []

    def step(name: str):  # type: ignore[no-untyped-def]
        async def run(state: RunState) -> RunState:
            ran.append(name)
            if name == "investigate":
                # Someone stops the agents while the first step is still running.
                await control.flip(is_paused=True, changed_by="user:ana", reason="test")
            return {}

        return _controlled(run)

    graph = StateGraph(RunState)
    for name in ("investigate", "draft", "verify"):
        graph.add_node(name, step(name))
    graph.add_edge(START, "investigate")
    graph.add_edge("investigate", "draft")
    graph.add_edge("draft", "verify")
    graph.add_edge("verify", END)
    run = graph.compile(checkpointer=InMemorySaver())
    config: RunnableConfig = {"configurable": {"thread_id": "case-1"}}

    with pytest.raises(control.AgentsPausedError):
        await run.ainvoke({"case_id": "case-1"}, config, durability="sync")

    # The runner keeps trying every pass; nothing may move while the switch is on.
    deadline = time.monotonic() + PAUSE_FOR
    while time.monotonic() < deadline:
        with pytest.raises(control.AgentsPausedError):
            await run.ainvoke(None, config, durability="sync")
        await asyncio.sleep(0.5)
    assert ran == ["investigate"]

    await control.flip(is_paused=False, changed_by="user:sam", reason="test over")
    await run.ainvoke(None, config, durability="sync")

    assert ran == ["investigate", "draft", "verify"]
