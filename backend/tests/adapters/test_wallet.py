import json

import httpx
import pytest

from app.adapters.wallet import WalletAdapter
from app.domain.enums import EventType, Rail, SourceSystem
from app.mocks.scenario import stuck_transfer
from tests.factories import START

DEBIT = stuck_transfer(START).wallet[0]


@pytest.fixture
def adapter() -> WalletAdapter:
    return WalletAdapter(httpx.AsyncClient(), "http://source.test")


def test_wallet_debit_travels_on_the_rail_it_was_sent_over(adapter: WalletAdapter) -> None:
    event = adapter.normalise(json.dumps(DEBIT))

    assert event.source_system is SourceSystem.WALLET_LEDGER
    assert event.rail is Rail.ONELINK_IBFT
    assert event.event_type is EventType.DEBITED
    assert event.end_to_end_id is None


def test_internal_wallet_transfer_is_referenced_by_its_ledger_id(adapter: WalletAdapter) -> None:
    event = adapter.normalise(json.dumps(DEBIT | {"network": "INTERNAL"}))

    assert event.rail is Rail.WALLET
    assert event.end_to_end_id == "KP-77120"
