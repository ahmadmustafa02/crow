from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.enums import DiagnosisLabel
from app.simulator.live import live_payment

NOW = datetime(2026, 12, 14, 13, 0, 0, 123, tzinfo=UTC)


@pytest.mark.parametrize("problem", list(DiagnosisLabel))
@pytest.mark.parametrize("seed", range(25))
def test_records_are_all_in_the_past_and_do_not_name_the_problem(
    problem: DiagnosisLabel, seed: int
) -> None:
    events, debit_id = live_payment(
        amount=Decimal(25_000), bank="HBL", problem=problem, now=NOW, seed=seed
    )

    assert all(event.occurred_at < NOW for event in events)
    assert events[0].occurred_at <= NOW - timedelta(minutes=45)
    assert debit_id in {event.source_event_id for event in events}
    assert {event.beneficiary_institution for event in events} == {"HBL"}
    assert not any(
        problem in event.raw_payload.lower() for event in events if problem != "reversed"
    )
