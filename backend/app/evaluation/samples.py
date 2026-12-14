"""Generated scenarios with known answers.

TODO(Saad): stand-in for the payment simulator (M1). Once it writes its runs as a file of
:class:`Scenario` lines, evaluate that file and delete this module.
"""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from random import Random
from typing import Any

from app.correlation.rules import PAKISTAN_TIME, STUCK_AFTER
from app.domain.enums import (
    ComplaintChannel,
    DiagnosisLabel,
    EventType,
    Rail,
    SlaCategory,
    SourceSystem,
)
from app.evaluation.scenario import Language, Noise, Scenario
from app.schemas import ComplaintIn, EventIn

_FIRST_DAY = datetime(2026, 10, 1, tzinfo=UTC)
_DAYS = 45

_BANKS = ("ALFALAH", "HBL", "MCB", "MEEZAN", "UBL")
_WALLETS = ("EASYPAISA", "JAZZCASH", "SADAPAY")
_AMOUNTS = (500, 1_500, 2_000, 5_000, 12_500, 25_000, 45_000, 80_000, 150_000)

_NOT_RECEIVED = {
    Language.ENGLISH: "I sent Rs {amount} to {bank} and it has not arrived. Where is my money?",
    Language.URDU: "میں نے {bank} میں {amount} روپے بھیجے تھے لیکن ابھی تک نہیں پہنچے۔",  # noqa: RUF001
    Language.ROMAN_URDU: "Maine {bank} mein {amount} rupay bheje thay, abhi tak nahi pohanche.",
}
_CHARGED_TWICE = {
    Language.ENGLISH: "Rs {amount} was taken from my account twice for one transfer to {bank}.",
    Language.URDU: "{bank} کی ایک ہی ٹرانزیکشن پر میرے اکاؤنٹ سے {amount} روپے دو بار کٹ گئے۔",  # noqa: RUF001
    Language.ROMAN_URDU: "Ek hi transfer pe mere account se {amount} rupay do dafa kat gaye.",
}

type _Steps = list[tuple[EventType, float]]
"""What happens to a transfer, and how many minutes after it starts."""


def generate(seed: int, count: int) -> Iterator[Scenario]:
    """Yield ``count`` scenarios, always the same ones for a seed. Every outcome comes up."""
    random = Random(seed)  # noqa: S311  Test data, not a secret.
    for number in range(count):
        yield _Incident(random, f"{seed}-{number}").build(number)


class _Incident:
    def __init__(self, random: Random, key: str) -> None:
        self._random = random
        self._key = key
        self._rail = random.choices(
            (Rail.ONELINK_IBFT, Rail.RAAST, Rail.WALLET), weights=(5, 3, 2)
        )[0]
        wallet = random.choice(_WALLETS)
        self._transfer: dict[str, Any] = {
            "amount": Decimal(random.choice(_AMOUNTS)),
            "sender_account": f"03{random.randrange(10**9):09}",
            "sender_institution": wallet,
            "beneficiary_account": f"PK{random.randrange(10**18):018}",
            "beneficiary_institution": (
                wallet if self._rail is Rail.WALLET else random.choice(_BANKS)
            ),
        }
        self._start = _FIRST_DAY + timedelta(minutes=random.randrange(_DAYS * 24 * 60))
        self._events: list[EventIn] = []

    def build(self, number: int) -> Scenario:
        kinds: tuple[Callable[[], tuple[DiagnosisLabel, ...]], ...] = (
            self._stuck,
            self._reversed,
            self._credited_late,
            self._duplicate,
            self._no_fault,
        )
        labels = kinds[number % len(kinds)]()
        disputed = self._events[-1]
        noise = self._random.choices(tuple(Noise), weights=(7, 2, 1))[0]
        if noise is Noise.AMBIGUOUS:
            self._pay_someone_else()
        language = self._random.choice(tuple(Language))
        return Scenario(
            events=tuple(self._events),
            complaint=self._complain(labels, noise, language),
            payment_event_id=disputed.source_event_id,
            labels=labels,
            noise=noise,
            language=language,
        )

    def _stuck(self) -> tuple[DiagnosisLabel, ...]:
        self._pay(
            self._random.choice(
                (
                    [],
                    [(EventType.FORWARDED, 0.1), (EventType.TIMED_OUT, 1)],
                    [(EventType.FORWARDED, 0.1), (EventType.FAILED, 1)],
                )
            )
        )
        return (DiagnosisLabel.STUCK,)

    def _reversed(self) -> tuple[DiagnosisLabel, ...]:
        returned_after = self._random.uniform(3, 300)
        self._pay(
            [
                (EventType.FORWARDED, 0.1),
                (self._random.choice((EventType.FAILED, EventType.TIMED_OUT)), 1),
                (EventType.REVERSED, returned_after),
            ]
        )
        return (DiagnosisLabel.REVERSED,)

    def _credited_late(self) -> tuple[DiagnosisLabel, ...]:
        allowed = STUCK_AFTER[self._rail].total_seconds() / 60
        self._pay(
            [
                (EventType.FORWARDED, 0.1),
                (EventType.CREDITED, allowed + self._random.uniform(5, 600)),
            ]
        )
        return (DiagnosisLabel.CREDITED_LATE,)

    def _no_fault(self) -> tuple[DiagnosisLabel, ...]:
        self._pay([(EventType.FORWARDED, 0.1), (EventType.CREDITED, self._random.uniform(0.2, 1))])
        return (DiagnosisLabel.NO_FAULT,)

    def _duplicate(self) -> tuple[DiagnosisLabel, ...]:
        """Charge twice. Sometimes neither charge arrives, and then both labels apply."""
        is_also_stuck = self._random.random() < 0.3  # noqa: PLR2004
        gap = self._random.uniform(1, 9)
        self._pay([] if is_also_stuck else [(EventType.FORWARDED, 0.1), (EventType.CREDITED, 0.5)])
        self._pay([], start=gap)
        labels = (DiagnosisLabel.DUPLICATE, DiagnosisLabel.STUCK)
        return labels if is_also_stuck else labels[:1]

    def _pay_someone_else(self) -> None:
        """Add a transfer of the same amount on the same day that went well."""
        other = {"beneficiary_account": f"PK{self._random.randrange(10**18):018}"}
        self._pay([(EventType.FORWARDED, 0.1), (EventType.CREDITED, 0.5)], start=40, **other)

    def _pay(self, steps: _Steps, start: float = 0, **changes: Any) -> None:
        references = self._references()
        for event_type, minutes in [(EventType.DEBITED, 0.0), *steps]:
            if self._rail is Rail.WALLET and event_type in _SWITCH_STEPS:
                continue
            self._events.append(
                EventIn(
                    **(self._transfer | changes | references),
                    rail=self._rail,
                    source_system=self._source_of(event_type),
                    source_event_id=f"{self._key}-{len(self._events) + 1}",
                    event_type=event_type,
                    occurred_at=self._start + timedelta(minutes=start + minutes),
                    raw_payload="{}",
                )
            )

    def _references(self) -> dict[str, str]:
        if self._rail is Rail.ONELINK_IBFT:
            rrn = f"{self._random.randrange(10**12):012}"
            return {"rrn": rrn, "stan": rrn[-6:]}
        return {"end_to_end_id": f"E2E{self._random.randrange(10**12):012}"}

    def _source_of(self, event_type: EventType) -> SourceSystem:
        if self._rail is Rail.WALLET or event_type is EventType.DEBITED:
            return SourceSystem.WALLET_LEDGER
        return SourceSystem.RAAST if self._rail is Rail.RAAST else SourceSystem.ONELINK

    def _complain(
        self, labels: tuple[DiagnosisLabel, ...], noise: Noise, language: Language
    ) -> ComplaintIn:
        transfer = self._transfer
        texts = _CHARGED_TWICE if DiagnosisLabel.DUPLICATE in labels else _NOT_RECEIVED
        details: dict[str, Any] = {
            "transaction_at": self._start,
            "sender_account": transfer["sender_account"],
            "beneficiary_account": transfer["beneficiary_account"],
            "counterparty_institution": transfer["beneficiary_institution"],
        }
        if noise is not Noise.CLEAN:
            details = {
                "transaction_date": self._start.astimezone(PAKISTAN_TIME).date(),
                "sender_account": transfer["sender_account"][-4:],
                "counterparty_institution": transfer["beneficiary_institution"],
            }
        return ComplaintIn(
            customer_reference=f"CUS-{self._key}",
            channel=self._random.choice(tuple(ComplaintChannel)),
            received_at=max(event.occurred_at for event in self._events)
            + timedelta(hours=self._random.uniform(1, 48)),
            sla_category=self._random.choice(tuple(SlaCategory)),
            text=texts[language].format(
                amount=f"{transfer['amount']:,}", bank=transfer["beneficiary_institution"]
            ),
            amount=transfer["amount"],
            **details,
        )


# A transfer between two accounts of one wallet never reaches a switch.
_SWITCH_STEPS = frozenset({EventType.FORWARDED, EventType.TIMED_OUT})
