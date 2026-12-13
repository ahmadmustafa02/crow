"""Asking the model for a reply to the customer."""

import json
from collections.abc import Sequence
from decimal import Decimal

from app.agents.llm import Message, Model
from app.agents.phrases import allowed_phrases
from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import ComplaintChannel, DiagnosisLabel
from app.domain.institutions import name_of
from app.models import Event
from app.schemas.draft import Draft

_INSTRUCTIONS = (
    "Write a short, polite reply to a customer whose payment is described below. State only "
    "what the events show. Put one fact in each sentence. For every sentence that states a "
    "fact, give the IDs of the events that prove it and the type of what happened. Any other "
    "sentence must be copied exactly from the allowed phrases."
)

# BR-25.
_SHORT_CHANNELS = frozenset(
    {ComplaintChannel.WHATSAPP, ComplaintChannel.IN_APP, ComplaintChannel.SMS}
)
MAX_SHORT_CHARACTERS = 320
MAX_EMAIL_WORDS = 250


async def write_reply(
    model: Model,
    *,
    label: DiagnosisLabel,
    channel: ComplaintChannel,
    reference: str,
    events: Sequence[Event],
    problems: Sequence[str],
) -> Draft:
    """Draft a reply. ``problems`` says what was wrong with the previous attempt."""
    # Short IDs: a model copies "E2" reliably, and a UUID less so.
    ids = {f"E{number}": str(event.id) for number, event in enumerate(events, start=1)}
    request = {
        "diagnosis": label,
        "channel": channel,
        "case_reference": reference,
        "events": [_summary(short, event) for short, event in zip(ids, events, strict=True)],
        "allowed_phrases": sorted(allowed_phrases(reference)),
        "problems_with_previous_draft": list(problems),
    }
    draft = await model.complete(
        [Message("system", _INSTRUCTIONS), Message("user", json.dumps(request))], Draft
    )
    # An ID the model made up stays as it is. It matches no event, so the check blocks it.
    return Draft(
        sentences=tuple(
            sentence.model_copy(
                update={"event_ids": tuple(ids.get(key, key) for key in sentence.event_ids)}
            )
            for sentence in draft.sentences
        )
    )


def length_problem(channel: ComplaintChannel, text: str) -> str | None:
    """Explain how the reply breaks its channel's length limit, if it does (BR-25)."""
    if channel in _SHORT_CHANNELS:
        if len(text) > MAX_SHORT_CHARACTERS:
            return f"Too long: {len(text)} characters, at most {MAX_SHORT_CHARACTERS}"
    elif len(text.split()) > MAX_EMAIL_WORDS:
        return f"Too long: {len(text.split())} words, at most {MAX_EMAIL_WORDS}"
    return None


def _summary(short_id: str, event: Event) -> dict[str, str | None]:
    """Describe an event to the model. Account numbers are left out: it has no use for them."""
    local = event.occurred_at.astimezone(PAKISTAN_TIME)
    beneficiary = event.beneficiary_institution
    return {
        "id": short_id,
        "type": event.event_type,
        "amount": _rupees(event.amount),
        "time": f"{local:%I:%M} {'am' if local.hour < 12 else 'pm'}".lstrip("0"),  # noqa: PLR2004
        "date": f"{local.day} {local:%b}",
        "from": name_of(event.sender_institution),
        "to": name_of(beneficiary) if beneficiary else None,
    }


def _rupees(amount: Decimal) -> str:
    return f"PKR {amount:,.2f}".removesuffix(".00")
