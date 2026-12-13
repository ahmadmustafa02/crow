"""A provider that fills approved templates, so tests and the demo need no model."""

import json
from collections.abc import Sequence

from pydantic import BaseModel

from app.agents.llm import Message, ModelFailedError
from app.domain.enums import DiagnosisLabel, EventType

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
        "We are following this up and will write to you again.",
    ),
    DiagnosisLabel.REVERSED: (
        (EventType.DEBITED, EventType.REVERSED),
        "Please contact us if you cannot see it.",
    ),
    DiagnosisLabel.CREDITED_LATE: (
        (EventType.DEBITED, EventType.CREDITED),
        "We are sorry for the delay.",
    ),
    DiagnosisLabel.NO_FAULT: (
        (EventType.DEBITED, EventType.CREDITED),
        "Please ask the recipient to check their account.",
    ),
}


class MockProvider:
    """Answers drafting requests. It is not intelligent and makes no attempt to look so."""

    async def complete(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
        request = json.loads(messages[1].content)
        label = DiagnosisLabel(request["diagnosis"])
        if label not in _TOLD:
            raise ModelFailedError(f"no template for {label}")
        told, closing = _TOLD[label]
        sentences: list[dict[str, object]] = [{"text": "Assalam o Alaikum."}]
        for event_type in told:
            event = next((item for item in request["events"] if item["type"] == event_type), None)
            if event is not None:
                sentences.append(
                    {
                        "text": _FACTS[event_type].format_map(event),
                        "event_ids": [event["id"]],
                        "event_type": event_type,
                    }
                )
        sentences.append({"text": f"{closing} Ref {request['case_reference']}."})
        return json.dumps({"sentences": sentences})
