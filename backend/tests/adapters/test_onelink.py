import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.adapters.onelink import OneLinkAdapter
from app.domain.enums import EventType, Rail, SourceSystem
from app.mocks.scenario import RRN, STAN, stuck_transfer
from tests.factories import START

FORWARDED, TIMED_OUT = stuck_transfer(START).onelink


@pytest.fixture
def adapter() -> OneLinkAdapter:
    return OneLinkAdapter(httpx.AsyncClient(), "http://source.test")


def test_onelink_record(adapter: OneLinkAdapter) -> None:
    raw = json.dumps(TIMED_OUT)

    event = adapter.normalise(raw)

    assert event.source_system is SourceSystem.ONELINK
    assert event.rail is Rail.ONELINK_IBFT
    assert event.event_type is EventType.TIMED_OUT
    assert event.occurred_at == datetime(2026, 11, 10, 9, 0, 33, tzinfo=UTC)
    assert event.amount == Decimal("45000.00")
    assert (event.rrn, event.stan, event.response_code) == (RRN, STAN, "91")
    assert (event.sender_institution, event.beneficiary_institution) == ("KESTREL", "HBL")
    assert event.raw_payload == raw


def test_steps_under_one_record_id_are_different_events(adapter: OneLinkAdapter) -> None:
    ids = {
        adapter.normalise(json.dumps(record)).source_event_id for record in (FORWARDED, TIMED_OUT)
    }

    assert ids == {"1L-77120:forwarded", "1L-77120:timed_out"}


@pytest.mark.parametrize("stan", [None, "", "  "])
def test_missing_optional_field_stays_empty(adapter: OneLinkAdapter, stan: str | None) -> None:
    event = adapter.normalise(json.dumps(FORWARDED | {"stan": stan}))

    assert event.stan is None


@pytest.mark.parametrize(
    "change",
    [
        {"fromAccount": None},
        {"transactionId": ""},
        {"status": "SOMETHING_NEW"},
        {"amount": "45000.00"},
        {"amount": "000000000000"},
        {"statusTime": "2026-11-10T14:00:03"},
    ],
)
def test_unusable_record_is_refused(adapter: OneLinkAdapter, change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        adapter.normalise(json.dumps(FORWARDED | change))


async def test_fetches_records_since_the_given_time() -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text='[{"a": 1.50}]')

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        records = await OneLinkAdapter(client, "http://source.test").fetch(START)

    assert records == ['{"a": 1.50}']
    assert requests[0].url.params["since"] == "2026-11-10T09:00:00+00:00"
