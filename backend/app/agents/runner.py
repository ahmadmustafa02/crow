"""Starting, continuing and resuming the agent runs of cases.

The database says what should happen next, so nothing is lost if Crow stops between
recording a decision and acting on it: the next pass sees the same status and goes on.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any
from uuid import UUID

import httpx
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.chat_completions import configured_model
from app.agents.control import AgentsPausedError, is_paused
from app.agents.drafting import ReplyWriter
from app.agents.graph import CaseGraph, build_graph, hand_to_person
from app.agents.investigator import by_rules, configured_investigator
from app.agents.waiting import is_processing
from app.approvals.delivery import MockDelivery
from app.approvals.execution import NotApprovedError
from app.core.background import run_every
from app.core.config import Settings
from app.domain.enums import CaseStatus
from app.models import Case, Payment

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig
    from psycopg import AsyncConnection

logger = logging.getLogger(__name__)

# BR-23: steps in one run, from its start or from a person's decision to the next pause.
MAX_STEPS = 12

CHECKPOINT_SCHEMA = "agent_runs"

_RUNNABLE = (CaseStatus.INVESTIGATING, CaseStatus.EXECUTING)


async def serve_cases(settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Keep every case moving. Returns only by raising, if its storage cannot be opened."""
    async with (
        open_checkpointer(settings) as checkpointer,
        httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client,
    ):
        investigator = configured_investigator(settings, client, sessionmaker)
        graph = build_graph(
            sessionmaker,
            ReplyWriter(*(configured_model(settings, client) or ())),
            MockDelivery(),
            checkpointer,
            investigator.investigate_or_use_rules if investigator else by_rules,
        )
        await run_every(
            settings.case_run_interval_seconds,
            partial(advance_cases, sessionmaker, graph),
            name="case runs",
        )


async def advance_cases(sessionmaker: async_sessionmaker[AsyncSession], graph: CaseGraph) -> None:
    """Move every case that is not waiting for a person as far as it can go."""
    if await is_paused():
        return
    for case_id in await _runnable_cases(sessionmaker):
        try:
            await advance(graph, case_id)
        except AgentsPausedError:
            return
        except GraphRecursionError:
            async with sessionmaker.begin() as session:
                await hand_to_person(session, case_id, f"the run exceeded {MAX_STEPS} steps")
        except NotApprovedError as error:
            # Retrying cannot help: the stored reply is not the one that was approved.
            logger.error("case %s: %s", case_id, error)
            async with sessionmaker.begin() as session:
                await hand_to_person(session, case_id, "the approved reply was changed")
        except Exception:
            # One broken case must not stop the others.
            logger.exception("run of case %s failed; it will be tried again", case_id)


async def _runnable_cases(sessionmaker: async_sessionmaker[AsyncSession]) -> list[UUID]:
    """Return the cases that can move now, oldest first.

    A case whose payment is still being processed is left out rather than started, because
    every start is saved and this is asked every few seconds.
    """
    now = datetime.now(UTC)
    async with sessionmaker() as session:
        rows = await session.execute(
            select(Case, Payment)
            .join(Payment, Payment.id == Case.payment_id)
            .where(Case.status.in_(_RUNNABLE))
            .order_by(Case.received_at)
        )
        return [
            case.id
            for case, payment in rows
            if case.status is CaseStatus.EXECUTING or not is_processing(payment, now)
        ]


async def advance(graph: CaseGraph, case_id: UUID) -> None:
    """Run one case until it ends or waits for a person."""
    config: RunnableConfig = {
        "configurable": {"thread_id": str(case_id)},
        "recursion_limit": MAX_STEPS,
    }
    snapshot = await graph.aget_state(config)
    step: Any
    if snapshot.interrupts:
        # The value is not used: the gate reads the decision from the database.
        step = Command(resume=True)
    elif snapshot.next:
        step = None  # Stopped halfway, so continue after the last saved step.
    else:
        step = {"case_id": str(case_id), "problems": []}
    # "sync" saves each step before the next one starts.
    await graph.ainvoke(step, config, durability="sync")


@asynccontextmanager
async def open_checkpointer(settings: Settings) -> AsyncIterator[AsyncPostgresSaver]:
    """Connect LangGraph's storage, which has its own tables in its own schema."""
    url = str(settings.database_url).replace("postgresql+psycopg://", "postgresql://", 1)
    pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
        url,
        kwargs={
            "autocommit": True,
            "row_factory": dict_row,
            "options": f"-c search_path={CHECKPOINT_SCHEMA}",
        },
        min_size=1,
        max_size=4,
        check=AsyncConnectionPool.check_connection,
        open=False,
    )
    async with pool:
        # The state is plain JSON. Refusing every other type means that a changed
        # checkpoint row cannot make Crow build arbitrary objects.
        serializer = JsonPlusSerializer(allowed_msgpack_modules=None)
        checkpointer = AsyncPostgresSaver(pool, serde=serializer)
        await checkpointer.setup()
        yield checkpointer
