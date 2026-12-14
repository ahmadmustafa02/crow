import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.agents.investigator import Investigator
from app.agents.llm import Message, Model, ModelUnavailableError
from app.domain.enums import DiagnosisLabel
from app.evaluation.report import build_report, describe
from app.evaluation.runner import Sessions, run_scenarios
from app.evaluation.samples import generate
from app.evaluation.scenario import Noise
from app.models import AuditEntry, Payment
from tests.factories import payment

pytestmark = pytest.mark.integration


@pytest.fixture
async def engine(migrated_database: str) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(migrated_database)
    yield engine
    await engine.dispose()


def no_investigator(sessionmaker: Sessions) -> None:
    return None


class AlwaysStuck:
    """Calls every payment stuck, which is proved for some and refused for the others."""

    async def complete(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
        conclusion: dict[str, Any] = {
            "action": "conclude",
            "reasoning": "It did not arrive.",
            "labels": ["stuck"],
            "event_ids": ["E1"],
            "confidence": 0.9,
        }
        return json.dumps(conclusion)


class Outage(AlwaysStuck):
    """Answers once and is then gone."""

    has_answered = False

    async def complete(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
        if self.has_answered:
            raise ModelUnavailableError("down")
        self.has_answered = True
        return await super().complete(messages, schema)


async def test_rules_get_every_single_fault_right_and_miss_the_second_one(
    engine: AsyncEngine,
) -> None:
    results = [item async for item in run_scenarios(engine, generate(1, 40), no_investigator)]

    linked = [result for result in results if result.is_linked]
    assert all(result.is_right_payment for result in linked)
    assert all(result.by_rules == {result.scenario.labels[0]} for result in linked)
    assert all(
        result.is_linked is (result.scenario.noise is not Noise.AMBIGUOUS) for result in results
    )
    report = build_report(results, None)
    # Complaints that fit two payments are for a person, and the report says so.
    assert report.slices["ambiguous"].complaints > 0
    assert report.slices["ambiguous"].rules is None
    assert report.slices["decoys"].complaints == 8
    assert "not measured" in describe(report)


async def test_agent_is_scored_on_what_it_could_prove(engine: AsyncEngine) -> None:
    results = [
        item
        async for item in run_scenarios(
            engine,
            generate(1, 20),
            lambda sessionmaker: Investigator(Model(AlwaysStuck()), "test-model", sessionmaker),
        )
    ]

    report = build_report(results, "test-model")
    agent = report.slices["all"].agent
    assert agent is not None
    assert agent.labels[DiagnosisLabel.STUCK].recall == 1
    assert agent.labels[DiagnosisLabel.NO_FAULT].recall == 0
    # Credited and reversed payments are provably not stuck.
    assert report.no_finding == sum(
        result.is_linked
        and not {DiagnosisLabel.STUCK, DiagnosisLabel.DUPLICATE} & set(result.scenario.labels)
        for result in results
    )
    assert "test-model" in describe(report)


async def test_nothing_is_left_in_the_database(engine: AsyncEngine) -> None:
    assert len([item async for item in run_scenarios(engine, generate(1, 3), no_investigator)]) == 3

    async with AsyncSession(engine) as session:
        assert await session.scalar(select(func.count()).select_from(Payment)) == 0
        assert await session.scalar(select(func.count()).select_from(AuditEntry)) == 0


async def test_database_in_use_is_refused(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session:
        stored = payment()
        session.add(stored)
        await session.commit()
        try:
            with pytest.raises(ValueError, match="in use"):
                await anext(run_scenarios(engine, generate(1, 1), no_investigator))
        finally:
            await session.delete(stored)
            await session.commit()


async def test_outage_is_no_wrong_answer_and_keeps_the_results_so_far(
    engine: AsyncEngine,
) -> None:
    model = Model(Outage())
    results = run_scenarios(
        engine,
        generate(1, 5),
        lambda sessionmaker: Investigator(model, "test-model", sessionmaker),
    )

    assert (await anext(results)).by_agent == frozenset({DiagnosisLabel.STUCK})
    with pytest.raises(ModelUnavailableError):
        await anext(results)
