"""The approved replies, one for each finding a customer may be told about automatically."""

from collections.abc import Sequence

from app.agents import phrases
from app.agents.llm import ModelFailedError
from app.domain.enums import DiagnosisLabel, EventType
from app.schemas.draft import Draft, Sentence

type EventSummary = dict[str, str | None]

_FACTS = {
    EventType.DEBITED: "{amount} left your {from} account at {time} on {date}.",
    EventType.FORWARDED: "It was passed to {to} at {time}.",
    EventType.TIMED_OUT: "{to} had not confirmed it by {time}.",
    EventType.FAILED: "{to} did not accept it at {time}.",
    EventType.CREDITED: "{to} credited it at {time} on {date}.",
    EventType.REVERSED: "{amount} was returned to your {from} account at {time} on {date}.",
}

_TOLD = {
    DiagnosisLabel.STUCK: (
        (EventType.DEBITED, EventType.FORWARDED, EventType.TIMED_OUT, EventType.FAILED),
        phrases.FOLLOWING_UP,
    ),
    DiagnosisLabel.REVERSED: (
        (EventType.DEBITED, EventType.REVERSED),
        phrases.CONTACT_US,
    ),
    DiagnosisLabel.CREDITED_LATE: (
        (EventType.DEBITED, EventType.CREDITED),
        phrases.SORRY,
    ),
    DiagnosisLabel.NO_FAULT: (
        (EventType.DEBITED, EventType.CREDITED),
        phrases.ASK_RECIPIENT,
    ),
}


def fill_template(label: DiagnosisLabel, events: Sequence[EventSummary], reference: str) -> Draft:
    """Write the approved reply from a payment's events, citing each by its ``id``.

    Raises :class:`ModelFailedError` for a finding without a template: a person has to write
    about a double charge, because a reply only cites the case's own payment.
    """
    if label not in _TOLD:
        raise ModelFailedError(f"no template for {label}")
    told, closing = _TOLD[label]
    sentences = [Sentence(text=phrases.GREETING)]
    for event_type in told:
        event = next((item for item in events if item["type"] == event_type), None)
        if event is not None:
            sentences.append(
                Sentence(
                    text=_FACTS[event_type].format_map(event),
                    event_ids=(str(event["id"]),),
                    event_type=event_type,
                )
            )
    sentences += [Sentence(text=closing), Sentence(text=phrases.reference_line(reference))]
    return Draft(sentences=tuple(sentences))
