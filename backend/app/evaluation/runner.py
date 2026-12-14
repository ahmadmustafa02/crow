"""Putting scenarios through the real pipeline: correlation, linking and investigation."""

import logging
from collections.abc import AsyncIterator, Callable, Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.agents.investigator import Investigator
from app.agents.llm import ModelFailedError, ModelUnavailableError
from app.cases.intake import register
from app.correlation.ingest import ingest
from app.correlation.timeline import load_events
from app.evaluation.scenario import Scenario
from app.evaluation.scoring import LabelSet
from app.investigation.baseline import classify
from app.models import Complaint, Payment

logger = logging.getLogger(__name__)

type Sessions = async_sessionmaker[AsyncSession]
type MakeInvestigator = Callable[[Sessions], Investigator | None]
"""Returns ``None`` when there is no model to measure."""


@dataclass(frozen=True, slots=True)
class Result:
    scenario: Scenario
    is_linked: bool
    """False when the complaint was left for a person, who would pick the payment."""
    is_right_payment: bool = False
    by_rules: LabelSet = frozenset()
    by_agent: LabelSet | None = None
    """``None`` without a model. Empty if the model reached no proved finding."""


async def run_scenarios(
    engine: AsyncEngine, scenarios: Iterable[Scenario], make_investigator: MakeInvestigator
) -> AsyncIterator[Result]:
    """Run each scenario on its own, in a transaction that is rolled back.

    The database must hold no payments: others could match a scenario's complaint. An outage
    of the model raises :class:`ModelUnavailableError`, because counting it as a wrong answer
    would be misleading. The results so far have been handed out by then.
    """
    async with AsyncSession(engine) as session:
        if await session.scalar(select(Payment.id).limit(1)) is not None:
            raise ValueError("the database is in use; evaluate in an empty one")
    for number, scenario in enumerate(scenarios, start=1):
        async with engine.connect() as connection, connection.begin() as transaction:
            sessionmaker = async_sessionmaker(
                connection, join_transaction_mode="create_savepoint", expire_on_commit=False
            )
            result = await _run(sessionmaker, scenario, make_investigator(sessionmaker))
            await transaction.rollback()
        logger.info("scenario %s done", number)
        yield result


async def _run(
    sessionmaker: Sessions, scenario: Scenario, investigator: Investigator | None
) -> Result:
    async with sessionmaker.begin() as session:
        await ingest(session, scenario.events)
        case = (await register(session, scenario.complaint)).case
        if case.payment_id is None:
            return Result(scenario, is_linked=False)
        payment = await session.get_one(Payment, case.payment_id)
        events = (await load_events(session, [payment.id]))[payment.id]
        complaints = list(
            await session.scalars(select(Complaint).where(Complaint.case_id == case.id))
        )
    # As if the case were investigated the moment the complaint came in.
    now = scenario.complaint.received_at
    baseline = classify(payment, events, now)
    by_agent: LabelSet | None = None
    if investigator is not None:
        try:
            finding = await investigator.investigate(payment, events, complaints, now)
        except ModelUnavailableError:
            raise
        except ModelFailedError as error:
            logger.warning("no finding: %s", error)
            finding = None
        by_agent = frozenset(finding.diagnosis.labels if finding else ())
    return Result(
        scenario,
        is_linked=True,
        is_right_payment=scenario.payment_event_id in {event.source_event_id for event in events},
        by_rules=frozenset({baseline.label} if baseline.label else ()),
        by_agent=by_agent,
    )
