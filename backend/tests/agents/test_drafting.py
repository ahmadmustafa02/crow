from uuid import uuid4

import pytest

from app.agents.drafting import length_problem, write_reply
from app.agents.grounding import verify_grounding
from app.agents.llm import Model, ModelFailedError
from app.agents.mock_provider import MockProvider
from app.agents.phrases import allowed_phrases
from app.domain.enums import ComplaintChannel, DiagnosisLabel, EventType
from app.models import Event
from app.schemas.draft import Draft
from tests.factories import event

WHATSAPP = ComplaintChannel.WHATSAPP


def _events(*types: EventType) -> list[Event]:
    events = [event(event_type, minutes) for minutes, event_type in enumerate(types)]
    for item in events:
        item.id = uuid4()
    return events


async def _write(label: DiagnosisLabel, events: list[Event]) -> Draft:
    return await write_reply(
        Model(MockProvider()),
        label=label,
        channel=WHATSAPP,
        reference="CRW-000001",
        events=events,
        problems=[],
    )


@pytest.mark.parametrize(
    ("label", "outcome"),
    [
        (DiagnosisLabel.STUCK, EventType.TIMED_OUT),
        (DiagnosisLabel.STUCK, EventType.FAILED),
        (DiagnosisLabel.REVERSED, EventType.REVERSED),
        (DiagnosisLabel.CREDITED_LATE, EventType.CREDITED),
        (DiagnosisLabel.NO_FAULT, EventType.CREDITED),
    ],
)
async def test_every_template_is_proved_and_fits(label: DiagnosisLabel, outcome: EventType) -> None:
    events = _events(EventType.DEBITED, EventType.FORWARDED, outcome)

    draft = await _write(label, events)

    grounding = verify_grounding(
        draft, {str(item.id): item for item in events}, allowed_phrases("CRW-000001")
    )
    assert grounding.is_pass, grounding.ungrounded
    assert grounding.claims >= 2
    assert length_problem(WHATSAPP, draft.text) is None


async def test_stuck_reply() -> None:
    draft = await _write(
        DiagnosisLabel.STUCK,
        _events(EventType.DEBITED, EventType.FORWARDED, EventType.TIMED_OUT),
    )

    assert draft.text == (
        "Assalam o Alaikum. PKR 45,000 left your JazzCash account at 2:00 pm on 10 Nov. "
        "It was passed to HBL at 2:01 pm. HBL had not confirmed it by 2:02 pm. "
        "We are following this up and will write to you again. Ref CRW-000001."
    )


async def test_label_without_a_template_goes_to_a_person() -> None:
    with pytest.raises(ModelFailedError):
        await _write(DiagnosisLabel.DUPLICATE, _events(EventType.DEBITED))


def test_length_limits() -> None:
    assert length_problem(WHATSAPP, "x" * 320) is None
    assert length_problem(WHATSAPP, "x" * 321)
    assert length_problem(ComplaintChannel.PHONE, "word " * 250) is None
    assert length_problem(ComplaintChannel.EMAIL, "word " * 251)
