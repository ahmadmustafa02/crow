"""Generating one run: payments, their source records, complaints and the true labels."""

import json
import math
import random
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from app.adapters.base import SourceAdapter, event_id
from app.adapters.onelink import OneLinkAdapter
from app.adapters.raast import RaastAdapter
from app.adapters.wallet import WalletAdapter
from app.correlation.rules import PAKISTAN_TIME
from app.domain.enums import DiagnosisLabel, EventType, Rail, SlaCategory, SourceSystem
from app.schemas import ComplaintIn, EventIn

Record = dict[str, Any]

STUCK = DiagnosisLabel.STUCK
REVERSED = DiagnosisLabel.REVERSED
DUPLICATE = DiagnosisLabel.DUPLICATE
CREDITED_LATE = DiagnosisLabel.CREDITED_LATE
NO_FAULT = DiagnosisLabel.NO_FAULT

# Share of payments given each failure. ``no_fault`` payments complete normally and get a
# complaint anyway: the decoys the investigator must not blame.
DEFAULT_MIX: Mapping[DiagnosisLabel, float] = {
    STUCK: 0.03,
    REVERSED: 0.03,
    DUPLICATE: 0.02,
    CREDITED_LATE: 0.02,
    NO_FAULT: 0.03,
}

# A normal day, on which nearly every payment arrives.
ORDINARY_MIX: Mapping[DiagnosisLabel, float] = {
    STUCK: 0.002,
    REVERSED: 0.01,
    CREDITED_LATE: 0.004,
}

INSTITUTION = "KESTREL"
"""The EMI running Crow. Every payment is sent by one of its wallets."""

_RAILS = (Rail.ONELINK_IBFT, Rail.RAAST, Rail.WALLET)
_RAIL_WEIGHTS = (45, 35, 20)

# Bank code and the four letters its IBANs carry.
BANKS = {"HBL": "HABB", "UBL": "UNIL", "MCB": "MUCB", "MEEZAN": "MEZN", "ALFALAH": "ALFH"}

_CATEGORIES = (SlaCategory.CATEGORY_A, SlaCategory.CATEGORY_B, SlaCategory.MAJOR)
_CATEGORY_WEIGHTS = (60, 35, 5)
_ROUND_TO_THOUSANDS_FROM = 10_000
_CHANNELS = ("whatsapp", "in_app", "sms", "email", "phone")

_COMPLAINTS = {
    STUCK: "I sent Rs {amount} to {bank} on {day} and it has not arrived.",
    REVERSED: "My transfer of Rs {amount} to {bank} failed. Has my money come back?",
    DUPLICATE: "Rs {amount} was taken from my wallet twice for one transfer to {bank}.",
    CREDITED_LATE: "Rs {amount} to {bank} took hours to arrive. Why was it so late?",
    NO_FAULT: "I sent Rs {amount} to {bank} on {day} but they say they did not get it.",
}

# Payments happen between 08:00 and 23:00 Pakistan time.
_DAY_STARTS = timedelta(hours=8)
_DAY_LENGTH = timedelta(hours=15)


@dataclass(frozen=True, slots=True)
class Label:
    """The truth about one payment, for scoring the investigator."""

    transaction_id: str
    rail: Rail
    label: DiagnosisLabel
    amount: Decimal
    sender_account: str
    paid_at: datetime
    complaint_id: str | None
    """The complaint about this payment, if one was made."""


type Sourced = tuple[SourceSystem, Record]


@dataclass(frozen=True, slots=True)
class Incident:
    """One complaint with the records of the payments it is about, and the truth."""

    complaint: ComplaintIn
    records: list[Sourced]
    payment_event_id: str
    """The ``source_event_id`` of the debit the complaint is about."""
    label: DiagnosisLabel


@dataclass(slots=True)
class Run:
    seed: int
    records: list[Sourced] = field(default_factory=list)
    complaints: list[ComplaintIn] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    incidents: list[Incident] = field(default_factory=list)

    def events(self) -> list[EventIn]:
        """Every record as Crow's adapters read it, in the order the sources produced them."""
        events = [_normalise(source, record) for source, record in self.records]
        return sorted(events, key=lambda event: (event.occurred_at, event.source_event_id))

    def scenarios(self) -> list[dict[str, Any]]:
        """Each complaint with its payment's events and true label, as M4's evaluation reads
        them (``app.evaluation.scenario.Scenario``)."""
        return [
            {
                "events": [
                    _normalise(source, record).model_dump(mode="json")
                    for source, record in incident.records
                ],
                "complaint": incident.complaint.model_dump(mode="json"),
                "payment_event_id": incident.payment_event_id,
                "labels": [incident.label],
                "noise": "clean",
                "language": "english",
            }
            for incident in self.incidents
        ]

    @property
    def last_moment(self) -> datetime:
        """The latest time in the run. Crow refuses events and complaints from the future."""
        moments = [complaint.received_at for complaint in self.complaints]
        return max(moments + [event.occurred_at for event in self.events()])


def simulate(
    *,
    seed: int,
    payments: int,
    start: datetime,
    days: int = 1,
    mix: Mapping[DiagnosisLabel, float] = DEFAULT_MIX,
    has_complaints: bool = True,
) -> Run:
    """Make ``payments`` payments from ``start`` on. The same arguments give the same run."""
    rng = random.Random(seed)  # noqa: S311  Seeded on purpose; nothing secret is made.
    run = Run(seed)
    outcomes = _assign(rng, payments, mix)
    customers = [_wallet_number(rng) for _ in range(max(payments // 2, 1))]
    day = start.astimezone(PAKISTAN_TIME).replace(hour=0, minute=0, second=0, microsecond=0)
    for number, outcome in enumerate(outcomes):
        paid_at = day + timedelta(days=rng.randrange(days)) + _DAY_STARTS
        paid_at += timedelta(seconds=rng.randrange(int(_DAY_LENGTH.total_seconds())))
        payment = Payment(
            run=run,
            rng=rng,
            transaction_id=f"SIM{seed}-{number:06d}",
            rail=rng.choices(_RAILS, _RAIL_WEIGHTS)[0],
            sender=rng.choice(customers),
            amount=_amount(rng),
            paid_at=paid_at,
            reference_number=number,
        )
        payment.beneficiary(rng)
        complaint_about = payment.play(outcome)
        records = payment.records
        if outcome is DUPLICATE:
            # The wallet charged the customer again minutes later, but only one transfer went
            # out (BR-15): a second debit with no credit. The complaint is about that charge.
            again = payment.again(f"SIM{seed}-{number:06d}D", payments + number)
            again.debit_only()
            complaint_about = again
            records = payment.records + again.records
            run.labels.append(payment.label(DUPLICATE, None))
        complaint_id = None
        if outcome is not None and has_complaints:
            complaint_id = f"SIM{seed}-C{number:06d}"
            complaint = complaint_about.complaint(outcome, complaint_id)
            run.complaints.append(complaint)
            run.incidents.append(
                Incident(
                    complaint=complaint,
                    records=records,
                    payment_event_id=event_id(complaint_about.transaction_id, EventType.DEBITED),
                    label=outcome,
                )
            )
        run.labels.append(complaint_about.label(outcome or NO_FAULT, complaint_id))
    run.complaints.sort(key=lambda complaint: complaint.received_at)
    return run


def _assign(
    rng: random.Random, payments: int, mix: Mapping[DiagnosisLabel, float]
) -> list[DiagnosisLabel | None]:
    """Give exactly the configured share of payments each outcome, in a seeded order."""
    outcomes: list[DiagnosisLabel | None] = []
    for label, share in mix.items():
        outcomes += [label] * round(payments * share)
    if len(outcomes) > payments:
        raise ValueError("the failure mix adds up to more than every payment")
    outcomes += [None] * (payments - len(outcomes))
    rng.shuffle(outcomes)
    return outcomes


@dataclass(slots=True)
class Payment:
    run: Run
    rng: random.Random
    transaction_id: str
    rail: Rail
    sender: str
    amount: Decimal
    paid_at: datetime
    reference_number: int
    beneficiary_account: str = ""
    beneficiary_bank: str = ""
    last_record_at: datetime | None = None
    records: list[Sourced] = field(default_factory=list)

    def _keep(self, source: SourceSystem, record: Record) -> None:
        self.records.append((source, record))
        self.run.records.append((source, record))

    def beneficiary(self, rng: random.Random, bank: str | None = None) -> None:
        if self.rail is Rail.WALLET:
            self.beneficiary_account, self.beneficiary_bank = _wallet_number(rng), INSTITUTION
        else:
            self.beneficiary_bank = bank or rng.choice(list(BANKS))
            self.beneficiary_account = _iban(rng, BANKS[self.beneficiary_bank])

    def again(self, transaction_id: str, reference_number: int) -> "Payment":
        twin = Payment(
            run=self.run,
            rng=self.rng,
            transaction_id=transaction_id,
            rail=self.rail,
            sender=self.sender,
            amount=self.amount,
            paid_at=self.paid_at + timedelta(seconds=self.rng.randint(40, 300)),
            reference_number=reference_number,
        )
        twin.beneficiary_account, twin.beneficiary_bank = (
            self.beneficiary_account,
            self.beneficiary_bank,
        )
        return twin

    def play(self, outcome: DiagnosisLabel | None) -> "Payment":
        """Write this payment's records as each source would hold them."""
        {
            Rail.ONELINK_IBFT: self._onelink,
            Rail.RAAST: self._raast,
            Rail.WALLET: self._wallet_only,
        }[self.rail](outcome)
        return self

    def debit_only(self) -> None:
        self._ledger("DEBIT", 0)

    def depart(self) -> None:
        """Take the money and hand the payment to its rail, without an answer yet."""
        self._ledger("DEBIT", 0)
        if self.rail is Rail.ONELINK_IBFT:
            self._switch("FORWARDED", 0)
        else:
            self._message("ACSP", 0)

    def arrive(self, at: datetime) -> None:
        """The other bank confirms that the money is there."""
        seconds = (at - self.paid_at).total_seconds()
        if self.rail is Rail.ONELINK_IBFT:
            self._switch("CREDITED", seconds, response_code="00")
        else:
            self._message("ACCC", seconds)

    # 1LINK: stuck after 30 minutes without an outcome (BR-14).
    def _onelink(self, outcome: DiagnosisLabel | None) -> None:
        self._ledger("DEBIT", 0)
        forwarded = self.rng.randint(1, 5)
        self._switch("FORWARDED", forwarded)
        if outcome is STUCK:
            self._switch("TIMEOUT", forwarded + 30, response_code="91")
        elif outcome is REVERSED:
            self._switch("REJECTED", forwarded + self.rng.randint(5, 40), response_code="05")
            back = self.rng.randint(10 * 60, 4 * 3600)
            self._switch("REVERSED", back)
            self._ledger("REVERSAL", back + self.rng.randint(1, 30))
        elif outcome is CREDITED_LATE:
            self._switch("CREDITED", self.rng.randint(45 * 60, 5 * 3600))
        else:
            self._switch("CREDITED", forwarded + self.rng.randint(3, 60), response_code="00")

    # Raast: stuck after 10 minutes without an outcome (BR-14).
    def _raast(self, outcome: DiagnosisLabel | None) -> None:
        self._ledger("DEBIT", 0)
        accepted = self.rng.randint(1, 3)
        self._message("ACSP", accepted)
        if outcome is REVERSED:
            self._message("RJCT", accepted + self.rng.randint(2, 20), reason_code="AC04")
            back = self.rng.randint(5 * 60, 2 * 3600)
            self._message("RTND", back)
            self._ledger("REVERSAL", back + self.rng.randint(1, 30))
        elif outcome is CREDITED_LATE:
            self._message("ACCC", self.rng.randint(20 * 60, 3 * 3600))
        elif outcome is not STUCK:
            self._message("ACCC", accepted + self.rng.randint(1, 15))

    # Wallet to wallet: stuck after 2 minutes without an outcome (BR-14).
    def _wallet_only(self, outcome: DiagnosisLabel | None) -> None:
        self._ledger("DEBIT", 0)
        if outcome is REVERSED:
            self._ledger("REVERSAL", self.rng.randint(5 * 60, 3600))
        elif outcome is CREDITED_LATE:
            self._ledger("CREDIT", self.rng.randint(10 * 60, 2 * 3600))
        elif outcome is not STUCK:
            self._ledger("CREDIT", self.rng.randint(1, 20))

    def _at(self, seconds: float) -> str:
        moment = self.paid_at + timedelta(seconds=seconds)
        self.last_record_at = max(moment, self.last_record_at or moment)
        return moment.isoformat()

    @property
    def _rrn(self) -> str:
        return f"{self.run.seed % 10_000:04d}{self.reference_number:08d}"

    @property
    def _stan(self) -> str:
        return f"{(self.run.seed * 7919 + self.reference_number) % 1_000_000:06d}"

    def _ledger(self, entry_type: str, seconds: int) -> None:
        record: Record = {
            "transactionId": self.transaction_id,
            "entryType": entry_type,
            "network": {Rail.ONELINK_IBFT: "1LINK", Rail.RAAST: "RAAST"}.get(self.rail, "INTERNAL"),
            "postedAt": self._at(seconds),
            "amount": f"{self.amount:.2f}",
            "wallet": self.sender,
            "institution": INSTITUTION,
            "toAccount": self.beneficiary_account,
            "toBank": self.beneficiary_bank,
        }
        if self.rail is Rail.ONELINK_IBFT:
            record |= {"rrn": self._rrn, "stan": self._stan}
        elif self.rail is Rail.RAAST:
            record["endToEndId"] = self.transaction_id
        self._keep(SourceSystem.WALLET_LEDGER, record)

    def _switch(self, status: str, seconds: float, response_code: str | None = None) -> None:
        record: Record = {
            "transactionId": f"1L-{self.transaction_id}",
            "status": status,
            "statusTime": self._at(seconds),
            "amount": f"{int(self.amount * 100):012d}",
            "fromAccount": self.sender,
            "fromBank": INSTITUTION,
            "toAccount": self.beneficiary_account,
            "toBank": self.beneficiary_bank,
            "rrn": self._rrn,
            "stan": self._stan,
        }
        if response_code:
            record["responseCode"] = response_code
        self._keep(SourceSystem.ONELINK, record)

    def _message(self, status: str, seconds: float, reason_code: str | None = None) -> None:
        record: Record = {
            "messageId": f"RST-{self.transaction_id}-{status}",
            "endToEndId": self.transaction_id,
            "status": status,
            "statusTime": self._at(seconds),
            "amount": f"{self.amount:.2f}",
            "debtorAccount": self.sender,
            "debtorAgent": INSTITUTION,
            "creditorAccount": self.beneficiary_account,
            "creditorAgent": self.beneficiary_bank,
        }
        if reason_code:
            record["reasonCode"] = reason_code
        self._keep(SourceSystem.RAAST, record)

    def complaint(self, label: DiagnosisLabel, complaint_id: str) -> ComplaintIn:
        assert self.last_record_at is not None  # noqa: S101
        received_at = self.last_record_at + timedelta(minutes=self.rng.randint(20, 6 * 60))
        return ComplaintIn(
            external_id=complaint_id,
            customer_reference=f"KP-CUS-{self.sender}",
            channel=self.rng.choice(_CHANNELS),
            received_at=received_at,
            sla_category=self.rng.choices(_CATEGORIES, _CATEGORY_WEIGHTS)[0],
            text=_COMPLAINTS[label].format(
                amount=f"{self.amount:,.0f}",
                bank=self.beneficiary_bank,
                day=self.paid_at.strftime("%d %B"),
            ),
            amount=self.amount,
            transaction_at=self.paid_at,
            sender_account=self.sender,
            beneficiary_account=self.beneficiary_account,
            counterparty_institution=self.beneficiary_bank,
            # Two charges look alike, so a customer who was charged twice quotes the receipt
            # of the extra one.
            reference=(
                (self._rrn if self.rail is Rail.ONELINK_IBFT else self.transaction_id)
                if label is DUPLICATE
                else None
            ),
        )

    def label(self, label: DiagnosisLabel, complaint_id: str | None) -> Label:
        return Label(
            transaction_id=self.transaction_id,
            rail=self.rail,
            label=label,
            amount=self.amount,
            sender_account=self.sender,
            paid_at=self.paid_at,
            complaint_id=complaint_id,
        )


def _amount(rng: random.Random) -> Decimal:
    """PKR amounts as people send them: mostly a few thousand, rounded, now and then large."""
    rupees = math.exp(rng.gauss(9.3, 1.1))
    step = 1000 if rupees >= _ROUND_TO_THOUSANDS_FROM else 100
    return Decimal(min(max(round(rupees / step) * step, 100), 900_000))


def _wallet_number(rng: random.Random) -> str:
    return f"03{rng.randrange(10**9):09d}"


def _iban(rng: random.Random, bank: str) -> str:
    return f"PK{rng.randrange(10, 100)}{bank}{rng.randrange(10**16):016d}"


def _normalise(source: SourceSystem, record: Record) -> EventIn:
    return _ADAPTERS[source].normalise(json.dumps(record, separators=(",", ":")))


def _adapter(kind: type[SourceAdapter]) -> SourceAdapter:
    # ``normalise`` needs no connection, so the adapter is made without one.
    return kind.__new__(kind)


_ADAPTERS = {
    adapter.source_system: _adapter(adapter)
    for adapter in (WalletAdapter, OneLinkAdapter, RaastAdapter)
}
