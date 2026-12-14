import json
from collections.abc import Sequence
from uuid import uuid4

import pytest
from pydantic import BaseModel

from app.agents.drafting import ReplyWriter, length_problem, missing_facts
from app.agents.grounding import verify_grounding
from app.agents.llm import Message, Model, ModelFailedError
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


async def _write(
    label: DiagnosisLabel, events: list[Event], writer: ReplyWriter | None = None
) -> Draft:
    reply = await (writer or ReplyWriter()).write(
        label=label,
        channel=WHATSAPP,
        reference="CRW-000001",
        events=events,
        problems=[],
    )
    return reply.draft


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


async def test_invented_event_id_is_kept_so_that_the_check_blocks_it() -> None:
    class Inventor:
        async def complete(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
            claim = {"text": "PKR 45,000 left.", "event_ids": ["E9"], "event_type": "debited"}
            return json.dumps({"sentences": [claim]})

    writer = ReplyWriter(Model(Inventor()), "test-model")

    draft = await _write(DiagnosisLabel.STUCK, _events(EventType.DEBITED), writer)

    assert draft.sentences[0].event_ids == ("E9",)


async def test_draft_must_tell_everything_the_template_tells() -> None:
    events = _events(EventType.DEBITED, EventType.FORWARDED, EventType.TIMED_OUT)
    draft = await _write(DiagnosisLabel.STUCK, events)
    shorter = Draft(sentences=draft.sentences[:3])
    vague = Draft(
        sentences=tuple(
            sentence.model_copy(update={"text": sentence.text.replace("HBL", "the bank")})
            for sentence in draft.sentences
        )
    )

    def missing(candidate: Draft) -> list[str]:
        return missing_facts(
            candidate, label=DiagnosisLabel.STUCK, reference="CRW-000001", events=events
        )

    assert missing(draft) == []
    assert missing(vague) == ["This detail is missing: HBL"]
    assert missing(shorter) == ["This fact is missing: HBL had not confirmed it by 2:02 pm."]
