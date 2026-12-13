from uuid import uuid4

import pytest

from app.correlation.duplicates import Movements, is_duplicate, movements_of
from app.domain.enums import EventType, PaymentState, SourceSystem
from tests.factories import at, event


def _movements(*debits: float, credits: int = 0, is_reversed: bool = False) -> Movements:
    return Movements(uuid4(), tuple(at(minute) for minute in debits), credits, is_reversed)


@pytest.mark.parametrize(
    ("payment", "others", "expected"),
    [
        pytest.param(_movements(0, credits=1), [], False, id="single payment"),
        pytest.param(_movements(0, 1, credits=1), [], True, id="debited twice, one reference"),
        pytest.param(_movements(0, 30, credits=1), [], False, id="debits too far apart"),
        pytest.param(_movements(0, credits=1), [_movements(10)], True, id="at the window"),
        pytest.param(_movements(0, credits=1), [_movements(10.1)], False, id="past the window"),
        pytest.param(
            _movements(0, credits=1), [_movements(1, credits=1)], False, id="both delivered"
        ),
        pytest.param(
            _movements(5, credits=1),
            [_movements(0, is_reversed=True)],
            False,
            id="retry after a reversal",
        ),
        pytest.param(
            _movements(0, is_reversed=True), [_movements(5)], False, id="reversed payment itself"
        ),
        pytest.param(_movements(), [_movements(0)], False, id="never debited"),
    ],
)
def test_is_duplicate(payment: Movements, others: list[Movements], expected: bool) -> None:
    assert is_duplicate(payment, others) is expected


def test_one_debit_reported_by_two_sources_is_one_debit() -> None:
    events = [
        event(EventType.DEBITED, 0, source_system=SourceSystem.WALLET_LEDGER),
        event(EventType.DEBITED, 0.1, source_system=SourceSystem.ONELINK),
        event(EventType.CREDITED, 1, source_system=SourceSystem.ONELINK),
    ]

    movements = movements_of(uuid4(), PaymentState.CREDITED, events)

    assert len(movements.debits) == 1
    assert movements.credits == 1
