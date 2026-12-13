from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.events import MAX_BATCH_SIZE
from app.cases.intake import register
from app.correlation.ingest import ingest
from app.correlation.rules import PAKISTAN_TIME
from app.correlation.timeline import load_events
from app.investigation.baseline import classify
from app.models import Payment
from app.simulator.generate import Label, simulate

pytestmark = pytest.mark.integration


async def test_crow_reads_simulated_traffic_as_labelled(session: AsyncSession) -> None:
    run = simulate(seed=7, payments=400, start=datetime(2026, 10, 20, tzinfo=PAKISTAN_TIME))
    events = run.events()
    for start in range(0, len(events), MAX_BATCH_SIZE):
        await ingest(session, events[start : start + MAX_BATCH_SIZE])
    truth: dict[str | None, Label] = {
        label.complaint_id: label for label in run.labels if label.complaint_id
    }

    linked = agreed = 0
    for complaint in run.complaints:
        case = (await register(session, complaint)).case
        if case.payment_id is None:
            continue
        payment = await session.get_one(Payment, case.payment_id)
        payment_events = (await load_events(session, [payment.id]))[payment.id]
        expected = truth[complaint.external_id]
        # The wallet ledger names its records after the transaction.
        prefix = f"{expected.transaction_id}:"
        if any(event.source_event_id.startswith(prefix) for event in payment_events):
            linked += 1
            baseline = classify(payment, payment_events, datetime.now(UTC))
            agreed += baseline.label is expected.label

    assert len(run.complaints) == 52
    assert linked / len(run.complaints) >= 0.95
    assert agreed == linked
