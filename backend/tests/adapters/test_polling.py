import json

import httpx

from app.adapters.onelink import OneLinkAdapter
from app.adapters.polling import normalise_all
from app.domain.enums import EventType
from app.mocks.scenario import stuck_transfer
from tests.factories import START

FORWARDED, TIMED_OUT = stuck_transfer(START).onelink


def test_one_bad_record_does_not_hold_back_the_others() -> None:
    bad = json.dumps(FORWARDED | {"fromAccount": "not an account"})

    events, rejected = normalise_all(
        OneLinkAdapter(httpx.AsyncClient(), "http://source.test"),
        [bad, json.dumps(TIMED_OUT), "not json"],
    )

    assert [event.event_type for event in events] == [EventType.TIMED_OUT]
    assert [record.raw for record in rejected] == [bad, "not json"]
    assert rejected[0].reason == "sender_account: string_pattern_mismatch"
