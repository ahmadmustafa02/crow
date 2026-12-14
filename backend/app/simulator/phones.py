"""The customer's phone in the live demo.

The laptop shows a code, and whoever opens it on a phone is the customer, without signing in. A
code therefore allows very little: one payment and one complaint in each round that the officer
starts. Codes are kept in memory. The API is a single process, and a demo does not outlive it.
"""

import asyncio
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.domain.enums import DiagnosisLabel
from app.schemas.demo import DemoPayment

LIFETIME = timedelta(hours=3)
MAX_PHONES = 50

# Read out loud or typed by hand if the camera fails, so without look-alikes such as 0 and o.
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
_LENGTH = 10


@dataclass
class Round:
    payment: DemoPayment | None = None
    problem: DiagnosisLabel | None = None
    text: str | None = None
    case_id: UUID | None = None


@dataclass
class Phone:
    code: str
    expires_at: datetime
    is_open: bool = False
    round: Round = field(default_factory=Round)
    # Two taps on the same button must not make two payments.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class Phones:
    def __init__(self) -> None:
        self._phones: dict[str, Phone] = {}

    def add(self, now: datetime | None = None) -> Phone:
        now = now or datetime.now(UTC)
        self._phones = {
            code: phone for code, phone in self._phones.items() if phone.expires_at > now
        }
        if len(self._phones) >= MAX_PHONES:
            del self._phones[next(iter(self._phones))]
        code = "".join(secrets.choice(_ALPHABET) for _ in range(_LENGTH))
        self._phones[code] = phone = Phone(code, now + LIFETIME)
        return phone

    def find(self, code: str, now: datetime | None = None) -> Phone | None:
        phone = self._phones.get(code)
        return phone if phone and phone.expires_at > (now or datetime.now(UTC)) else None
