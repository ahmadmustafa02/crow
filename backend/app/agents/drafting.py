"""Writing the reply to the customer.

The approved template for the finding decides which facts the customer is told. A language model
puts them into words, and every sentence then has to pass the evidence check (BR-22). Without a
model, or while it cannot be reached, the template itself is the reply.
"""

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.agents.llm import Message, Model, ModelUnavailableError
from app.agents.templates import EventSummary, fill_template
from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import ComplaintChannel, DiagnosisLabel
from app.domain.institutions import name_of
from app.models import Event
from app.schemas.draft import Draft

logger = logging.getLogger(__name__)

TEMPLATE = "template"

_INSTRUCTIONS = """\
You write to a customer of a payment company in Pakistan about a payment they complained about.
Write the way a kind, capable person in support would: simple, natural English, one short
sentence for each fact.

- Tell every one of the facts, in the given order, in your own words. Cite its id in event_ids
  and copy its event_type.
- The first fact needs the amount, the time and the date. Every other fact needs its time.
- Always call the banks by their names. The customer's account is at "from", the recipient's is
  at "to". Never write only "the bank".
- Start the first fact with "We can see that" or "Our records show that", and no other.
- Use one of these verbs for each event_type, in a complete sentence:
  debited: "left" or "was taken from". forwarded: "was passed to" or "was sent to".
  timed_out: "had not confirmed it by". failed: "did not accept".
  credited: "was credited to the recipient's" account. reversed: "was returned to your" account.
- Join the facts so that they read as one message, with words such as "then" or "but".
  For example: "Our records show that PKR 900 left your Easypaisa account at 9:15 am on 3 Mar."
  "It was then sent to Meezan Bank at 9:16 am." "But Meezan Bank did not accept it at 9:17 am."
- Only the account at "from" is the customer's. Never call the recipient's account "your" account.
- Add nothing else: no reason, promise, guess or advice.
- Around the facts, copy opening first and closing last, word for word, as sentences without
  event_ids and event_type.
- Stay under max_characters.
- If there are problems_with_previous_draft, do not repeat them."""

# BR-25.
_SHORT_CHANNELS = frozenset(
    {ComplaintChannel.WHATSAPP, ComplaintChannel.IN_APP, ComplaintChannel.SMS}
)
MAX_SHORT_CHARACTERS = 320
MAX_EMAIL_WORDS = 250


@dataclass(frozen=True, slots=True)
class WrittenReply:
    draft: Draft
    written_by: str
    """The model's name, or ``TEMPLATE``."""


class ReplyWriter:
    """The drafter agent (M5)."""

    def __init__(self, model: Model | None = None, name: str = TEMPLATE) -> None:
        self._model = model
        self._name = name

    async def write(
        self,
        *,
        label: DiagnosisLabel,
        channel: ComplaintChannel,
        reference: str,
        events: Sequence[Event],
        problems: Sequence[str],
        use_model: bool = True,
    ) -> WrittenReply:
        """Draft a reply. ``problems`` says what was wrong with the previous attempt."""
        # Short IDs: a model copies "E2" reliably, and a UUID less so.
        ids = {f"E{number}": str(event.id) for number, event in enumerate(events, start=1)}
        summaries = [_summary(short, event) for short, event in zip(ids, events, strict=True)]
        draft = fill_template(label, summaries, reference)
        written_by = TEMPLATE
        if self._model is not None and use_model:
            try:
                draft = await self._model.complete(
                    _request(draft, summaries, channel, problems), Draft
                )
                written_by = self._name
            except ModelUnavailableError as error:
                logger.warning("%s; using the template for this reply", error)
        # An ID the model made up stays as it is. It matches no event, so the check blocks it.
        return WrittenReply(
            Draft(
                sentences=tuple(
                    sentence.model_copy(
                        update={"event_ids": tuple(ids.get(key, key) for key in sentence.event_ids)}
                    )
                    for sentence in draft.sentences
                )
            ),
            written_by,
        )


def _request(
    approved: Draft,
    events: Sequence[EventSummary],
    channel: ComplaintChannel,
    problems: Sequence[str],
) -> list[Message]:
    """Ask for what the approved reply tells, without showing its words: a model copies them."""
    told = {key for sentence in approved.sentences for key in sentence.event_ids}
    phrases = [sentence.text for sentence in approved.sentences if sentence.event_type is None]
    request = {
        "channel": channel,
        "max_characters": MAX_SHORT_CHARACTERS,
        "opening": phrases[0],
        "facts": [
            {"event_type" if key == "type" else key: value for key, value in event.items()}
            for event in events
            if event["id"] in told
        ],
        "closing": phrases[1:],
        "problems_with_previous_draft": list(problems),
    }
    return [Message("system", _INSTRUCTIONS), Message("user", json.dumps(request))]


def missing_facts(
    draft: Draft, *, label: DiagnosisLabel, reference: str, events: Sequence[Event]
) -> list[str]:
    """Name what the approved reply tells the customer and this draft leaves out.

    The amount and the banks count too: a reply that says only "the bank" helps nobody.
    """
    summaries = [_summary(str(event.id), event) for event in events]
    approved = fill_template(label, summaries, reference)
    told = {sentence.event_type for sentence in draft.sentences}
    problems = [
        f"This fact is missing: {sentence.text}"
        for sentence in approved.sentences
        if sentence.event_type is not None and sentence.event_type not in told
    ]
    details = {event[key] for event in summaries for key in ("amount", "from", "to")}
    return problems + [
        f"This detail is missing: {detail}"
        for detail in sorted(filter(None, details))
        if detail in approved.text and detail not in draft.text
    ]


def length_problem(channel: ComplaintChannel, text: str) -> str | None:
    """Explain how the reply breaks its channel's length limit, if it does (BR-25)."""
    if channel in _SHORT_CHANNELS:
        if len(text) > MAX_SHORT_CHARACTERS:
            return f"Too long: {len(text)} characters, at most {MAX_SHORT_CHARACTERS}"
    elif len(text.split()) > MAX_EMAIL_WORDS:
        return f"Too long: {len(text.split())} words, at most {MAX_EMAIL_WORDS}"
    return None


def _summary(short_id: str, event: Event) -> EventSummary:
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
