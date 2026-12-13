from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import DiagnosisLabel, Rail, SourceSystem
from app.schemas import ComplaintIn, EventIn
from app.simulator.cli import write
from app.simulator.generate import DEFAULT_MIX, Run, simulate

START = datetime(2026, 10, 20, tzinfo=PAKISTAN_TIME)
SEED = 20261020


@pytest.fixture(scope="module")
def big_run() -> Run:
    return simulate(seed=SEED, payments=5000, start=START)


def test_same_seed_writes_the_same_files(tmp_path: Path) -> None:
    for name in ("first", "second"):
        write(simulate(seed=SEED, payments=300, start=START), tmp_path / name)

    for file in ("events.jsonl", "complaints.jsonl", "labels.csv", "scenarios.jsonl"):
        assert (tmp_path / "first" / file).read_bytes() == (tmp_path / "second" / file).read_bytes()


def test_another_seed_makes_other_traffic() -> None:
    first = simulate(seed=1, payments=50, start=START)
    second = simulate(seed=2, payments=50, start=START)

    assert first.events() != second.events()


def test_failure_rates_match_the_mix(big_run: Run) -> None:
    complained = Counter(label.label for label in big_run.labels if label.complaint_id)

    for label, share in DEFAULT_MIX.items():
        assert abs(complained[label] / 5000 - share) <= 0.005, label


def test_every_complaint_has_its_true_label(big_run: Run) -> None:
    labelled = {label.complaint_id for label in big_run.labels if label.complaint_id}

    assert labelled == {complaint.external_id for complaint in big_run.complaints}


def test_traffic_covers_every_rail_and_source(big_run: Run) -> None:
    events = big_run.events()

    assert {event.rail for event in events} == set(Rail)
    assert {event.source_system for event in events} == set(SourceSystem)
    assert all(event.amount > 0 for event in events)


def test_duplicate_is_two_charges_of_one_transfer(big_run: Run) -> None:
    duplicates = [label for label in big_run.labels if label.label is DiagnosisLabel.DUPLICATE]
    first, second = duplicates[0], duplicates[1]

    assert second.transaction_id == f"{first.transaction_id}D"
    assert (first.amount, first.sender_account) == (second.amount, second.sender_account)
    assert 0 < (second.paid_at - first.paid_at).total_seconds() <= 300


def test_events_are_in_source_order(big_run: Run) -> None:
    times = [event.occurred_at for event in big_run.events()]

    assert times == sorted(times)


def test_mix_cannot_exceed_every_payment() -> None:
    with pytest.raises(ValueError, match="more than every payment"):
        simulate(seed=1, payments=10, start=START, mix={DiagnosisLabel.STUCK: 1.5})


def test_scenarios_are_what_the_evaluation_reads(big_run: Run) -> None:
    scenarios = big_run.scenarios()

    assert len(scenarios) == len(big_run.complaints)
    for scenario in scenarios:
        events = [EventIn.model_validate(event) for event in scenario["events"]]
        ComplaintIn.model_validate(scenario["complaint"])
        assert [DiagnosisLabel(label) for label in scenario["labels"]] == scenario["labels"]
        assert scenario["payment_event_id"] in {event.source_event_id for event in events}
    duplicate = next(s for s in scenarios if s["labels"] == [DiagnosisLabel.DUPLICATE])
    assert sum(event["event_type"] == "debited" for event in duplicate["events"]) == 2
