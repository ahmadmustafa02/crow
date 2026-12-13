"""Checking that a drafted reply says only what the timeline proves (BR-22).

This is code, not a model. It reads the facts out of the sentence the customer will see,
rather than trusting the drafting model's own account of what it wrote.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import EventType
from app.domain.institutions import NAMES, name_of
from app.schemas.draft import Draft, Sentence

_AMOUNT = re.compile(
    r"(?:\b(?:PKR|Rs)\.?\s*(\d[\d,]*(?:\.\d+)?))"  # PKR 45,000
    r"|(\d[\d,]*(?:\.\d+)?)\s*(?:PKR|rupees|Rs)\b"  # 45,000 rupees
    r"|(?<![\d,.])(\d{1,3}(?:,\d{2,3})+(?:\.\d+)?)",  # 45,000
    re.IGNORECASE,
)
_TIME = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?::\d{2})?\s*([ap]\.?m\b)?", re.IGNORECASE)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DATE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({'|'.join(_MONTHS)})[a-z]*\b", re.IGNORECASE)
_NOON = 12


class TimelineEvent(Protocol):
    """The parts of an event that a sentence can be checked against."""

    @property
    def event_type(self) -> EventType: ...
    @property
    def occurred_at(self) -> datetime: ...
    @property
    def amount(self) -> Decimal: ...
    @property
    def sender_institution(self) -> str: ...
    @property
    def beneficiary_institution(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class Grounding:
    claims: int
    ungrounded: tuple[str, ...]
    """The sentences that state something the cited events do not prove."""

    @property
    def rate(self) -> Decimal:
        """Share of claims that are proved. A reply that claims nothing scores 0."""
        if not self.claims:
            return Decimal(0)
        proved = Decimal(self.claims - len(self.ungrounded))
        return (proved / self.claims).quantize(Decimal("0.01"))

    @property
    def is_pass(self) -> bool:
        # Not ``rate == 1``, which 299 of 300 would also round to.
        return self.claims > 0 and not self.ungrounded


def verify_grounding(draft: Draft, timeline: dict[str, TimelineEvent]) -> Grounding:
    """Check every sentence that states a fact against the events it cites."""
    claims = [sentence for sentence in draft.sentences if _is_claim(sentence)]
    ungrounded = tuple(
        sentence.text
        for sentence in claims
        if not any(
            _supports(event, sentence)
            for event_id in sentence.event_ids
            if (event := timeline.get(event_id)) is not None
        )
    )
    return Grounding(len(claims), ungrounded)


def _is_claim(sentence: Sentence) -> bool:
    """A sentence claims something if its author says so or if it contains a fact.

    The second part matters: a model that forgets to cite a sentence must not get that
    sentence past the check.
    """
    return bool(
        sentence.event_type is not None
        or sentence.event_ids
        or _amounts(sentence.text)
        or _TIME.search(sentence.text)
        or _DATE.search(sentence.text)
        or _institutions(sentence.text)
    )


def _supports(event: TimelineEvent, sentence: Sentence) -> bool:
    """Whether this one event proves everything the sentence says.

    Facts are not pooled across events: a true amount from one and a true time from
    another can still add up to something that never happened.
    """
    local = event.occurred_at.astimezone(PAKISTAN_TIME)
    involved = {event.sender_institution, event.beneficiary_institution}
    return (
        sentence.event_type is event.event_type
        and all(amount == event.amount for amount in _amounts(sentence.text))
        and all(_is_at(local, match) for match in _TIME.finditer(sentence.text))
        and all(_is_on(local, match) for match in _DATE.finditer(sentence.text))
        and _institutions(sentence.text) <= involved
    )


def _amounts(text: str) -> list[Decimal]:
    return [
        Decimal(next(group for group in match.groups() if group).replace(",", ""))
        for match in _AMOUNT.finditer(text)
    ]


def _is_at(local: datetime, match: re.Match[str]) -> bool:
    hour, minute, half = int(match[1]), int(match[2]), (match[3] or "").lower()
    if half:
        hour = hour % _NOON + (_NOON if half.startswith("p") else 0)
    return (hour, minute) == (local.hour, local.minute)


def _is_on(local: datetime, match: re.Match[str]) -> bool:
    return (int(match[1]), _MONTHS.index(match[2].lower()) + 1) == (local.day, local.month)


def _institutions(text: str) -> set[str]:
    return {code for code in NAMES if _mentions(text, (code, name_of(code)))}


def _mentions(text: str, names: Iterable[str]) -> bool:
    return any(re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) for name in names)


def describe(grounding: Grounding) -> Sequence[str]:
    """Explain the failures in words a drafting model can act on."""
    return [f"Not proved by the events it cites: {text}" for text in grounding.ungrounded]
