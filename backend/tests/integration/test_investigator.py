"""The investigator agent, with a scripted model in place of a real one."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents import control
from app.agents.graph import build_graph
from app.agents.investigator import (
    MAX_STEPS,
    OUTAGE_PAUSE_SECONDS,
    RULE_BASELINE,
    Finding,
    Investigator,
)
from app.agents.llm import Message, Model, ModelFailedError, ModelUnavailableError
from app.agents.mock_provider import MockProvider
from app.agents.runner import advance_cases
from app.approvals.delivery import MockDelivery
from app.cases.intake import register
from app.correlation.ingest import ingest
from app.correlation.timeline import load_events
from app.domain.enums import CaseStatus, DiagnosisLabel, EventType
from app.models import AuditEntry, Case, DraftedAction, Event, Payment
from tests.factories import BENEFICIARY, SENDER, at, complaint, complaint_in, event_in

pytestmark = pytest.mark.integration

type Json = dict[str, Any]

STUCK = (EventType.DEBITED, EventType.FORWARDED, EventType.TIMED_OUT)
NOW = at(24 * 60)


def conclude(*labels: str, cite: Sequence[str] = ("E1",), confidence: float = 0.9) -> Json:
    return {
        "action": "conclude",
        "reasoning": "The records show it.",
        "labels": labels,
        "event_ids": cite,
        "confidence": confidence,
    }


SEARCH: Json = {"action": "search_payments", "within_hours": 1}


class ScriptedModel:
    """Gives each answer in turn, repeating the last, and keeps what it was told."""

    def __init__(self, *answers: Json | Exception) -> None:
        self._answers = list(answers)
        self.conversations: list[list[Message]] = []

    async def complete(self, messages: Sequence[Message], schema: type[BaseModel]) -> str:
        self.conversations.append(list(messages))
        answer = self._answers.pop(0) if len(self._answers) > 1 else self._answers[0]
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer)

    @property
    def request(self) -> Json:
        content: Json = json.loads(self.conversations[0][1].content)
        return content

    @property
    def last_result(self) -> Json:
        """What the last tool call returned, or why the last conclusion was sent back."""
        content: Json = json.loads(self.conversations[-1][-1].content)
        return content


@dataclass
class Office:
    """One payment to investigate."""

    session: AsyncSession
    sessionmaker: async_sessionmaker[AsyncSession]

    async def pay(self, *steps: EventType, start: float = 0, **fields: Any) -> Payment:
        events = [event_in(step, start + n * 0.1, **fields) for n, step in enumerate(steps)]
        payment_id = (await ingest(self.session, events))[0].event.payment_id
        return await self.session.get_one(Payment, payment_id)

    async def pay_again(self, *steps: EventType, start: float = 3) -> Payment:
        return await self.pay(*steps, start=start, rrn="634412345679", stan="004212")

    async def investigate(
        self,
        payment: Payment,
        model: ScriptedModel,
        *,
        now: datetime = NOW,
        or_use_rules: bool = False,
        text: str = "It has not arrived.",
    ) -> Finding | None:
        events: list[Event] = (await load_events(self.session, [payment.id]))[payment.id]
        investigator = Investigator(Model(model), "test-model", self.sessionmaker)
        run = investigator.investigate_or_use_rules if or_use_rules else investigator.investigate
        return await run(payment, events, [complaint(text=text)], now)


@pytest.fixture
def office(session: AsyncSession, sessionmaker: async_sessionmaker[AsyncSession]) -> Office:
    return Office(session, sessionmaker)


async def test_finding_names_the_model_and_the_events_it_rests_on(office: Office) -> None:
    payment = await office.pay(*STUCK)

    finding = await office.investigate(payment, ScriptedModel(conclude("stuck", cite=["E3"])))

    assert finding is not None
    assert finding.diagnosis.labels == (DiagnosisLabel.STUCK,)
    assert finding.diagnosis.source == "test-model"
    [event_id] = finding.diagnosis.event_ids
    assert (await office.session.get_one(Event, event_id)).event_type is EventType.TIMED_OUT


async def test_model_sees_the_records_but_no_account_or_reference(office: Office) -> None:
    payment = await office.pay(*STUCK)
    model = ScriptedModel(conclude("stuck"))

    await office.investigate(payment, model)

    told = model.conversations[0][1].content
    for secret in (SENDER, BENEFICIARY, payment.rrn, payment.stan):
        assert str(secret) not in told
    # Nothing that the model needs looks like an identifier to the redaction step.
    assert "[" not in told.replace("[{", "").replace("[]", "").replace('["', "")
    assert model.request["payment"]["outcome_due_by"] == "10 Nov 2026, 14:30:06"
    assert [event["type"] for event in model.request["payment"]["events"]] == list(STUCK)


async def test_number_in_urdu_digits_is_hidden_and_the_text_stays_readable(office: Office) -> None:
    payment = await office.pay(*STUCK)
    model = ScriptedModel(conclude("stuck"))

    await office.investigate(payment, model, text="میرا نمبر ۰۳۰۰۱۲۳۴۵۶۷ ہے")

    assert "میرا نمبر [ACCOUNT] ہے" in model.conversations[0][1].content


async def test_duplicate_is_found_by_searching(office: Office) -> None:
    delivered = await office.pay(EventType.DEBITED, EventType.FORWARDED, EventType.CREDITED)
    charged_again = await office.pay_again(EventType.DEBITED)
    model = ScriptedModel(
        SEARCH,
        {"action": "get_timeline", "payment": "P2"},
        conclude("duplicate", cite=["E1", "E2"]),
    )

    finding = await office.investigate(charged_again, model)

    [found] = json.loads(model.conversations[1][-1].content)["payments"]
    assert found["same_amount"] is True
    assert found["same_recipient"] is True
    assert finding is not None
    assert finding.trace is not None
    assert finding.trace["payments"] == {"P1": charged_again.id, "P2": delivered.id}
    cited = [
        await office.session.get_one(Event, event_id) for event_id in finding.diagnosis.event_ids
    ]
    assert {event.payment_id for event in cited} == {charged_again.id, delivered.id}


async def test_search_cannot_reach_another_customers_payments(office: Office) -> None:
    payment = await office.pay(*STUCK)
    await office.pay(*STUCK, sender_account="03009999999", rrn="999999999999", stan="999999")
    model = ScriptedModel(SEARCH, {"action": "get_timeline", "payment": "P2"}, conclude("stuck"))

    await office.investigate(payment, model)

    assert json.loads(model.conversations[1][-1].content) == {"payments": []}
    assert "no payment P2" in model.last_result["error"]


CREDITED = (EventType.DEBITED, EventType.FORWARDED, EventType.CREDITED)
REVERSED = (EventType.DEBITED, EventType.FORWARDED, EventType.FAILED, EventType.REVERSED)


@pytest.mark.parametrize(
    ("records", "claim", "correction"),
    [
        (STUCK, conclude("no_fault", cite=["E1"]), conclude("stuck")),
        (STUCK, conclude("stuck", cite=["E9"]), conclude("stuck")),
        (STUCK, conclude("duplicate", "stuck", cite=["E1"]), conclude("stuck")),
        (CREDITED, conclude("stuck", cite=["E1"]), conclude("no_fault", cite=["E3"])),
        (CREDITED, conclude("credited_late", cite=["E3"]), conclude("no_fault", cite=["E3"])),
        (REVERSED, conclude("stuck", cite=["E3"]), conclude("reversed", cite=["E4"])),
    ],
)
async def test_conclusion_the_records_contradict_is_sent_back(
    office: Office, records: tuple[EventType, ...], claim: Json, correction: Json
) -> None:
    payment = await office.pay(*records)
    model = ScriptedModel(claim, correction)

    finding = await office.investigate(payment, model)

    assert model.last_result["error"]
    assert finding is not None
    assert list(finding.diagnosis.labels) == list(correction["labels"])


async def test_returned_or_twice_charged_payment_is_not_called_normal(office: Office) -> None:
    payment = await office.pay(*REVERSED)
    await office.pay(EventType.CREDITED, start=5)
    model = ScriptedModel(conclude("no_fault", cite=["E5"]), conclude("reversed", cite=["E4"]))
    await office.investigate(payment, model)
    assert "returned" in model.last_result["error"]

    charged_twice = await office.pay(*CREDITED, start=60, rrn="634412345680", stan="004213")
    charged_twice.is_duplicate = True
    model = ScriptedModel(conclude("no_fault", cite=["E3"]))
    with pytest.raises(ModelFailedError):
        await office.investigate(charged_twice, model)
    assert "duplicate" in model.last_result["error"]


async def test_duplicate_comes_first_whatever_order_the_model_names_them_in(
    office: Office,
) -> None:
    await office.pay(EventType.DEBITED)
    payment = await office.pay_again(EventType.DEBITED)
    model = ScriptedModel(
        SEARCH,
        {"action": "get_timeline", "payment": "P2"},
        conclude("stuck", "duplicate", cite=["E1", "E2"]),
    )

    finding = await office.investigate(payment, model)

    assert finding is not None
    assert finding.diagnosis.labels == (DiagnosisLabel.DUPLICATE, DiagnosisLabel.STUCK)


async def test_duplicate_of_a_transfer_that_arrived_is_not_stuck(office: Office) -> None:
    await office.pay(EventType.DEBITED, EventType.FORWARDED, EventType.CREDITED)
    charged_again = await office.pay_again(EventType.DEBITED)
    look = {"action": "get_timeline", "payment": "P2"}
    cite = ["E1", "E2"]
    model = ScriptedModel(
        SEARCH, look, conclude("duplicate", "stuck", cite=cite), conclude("duplicate", cite=cite)
    )

    finding = await office.investigate(charged_again, model)

    assert finding is not None
    assert finding.diagnosis.labels == (DiagnosisLabel.DUPLICATE,)
    assert "duplicate alone" in model.last_result["error"]


async def test_late_credit_is_not_called_normal(office: Office) -> None:
    payment = await office.pay(EventType.DEBITED, EventType.FORWARDED)
    await office.pay(EventType.CREDITED, start=45)
    await office.session.refresh(payment)
    model = ScriptedModel(conclude("no_fault", cite=["E3"]), conclude("credited_late", cite=["E3"]))

    finding = await office.investigate(payment, model)

    assert "after outcome_due_by" in model.last_result["error"]
    assert finding is not None
    assert finding.diagnosis.labels == (DiagnosisLabel.CREDITED_LATE,)


async def test_two_transfers_on_different_hours_are_no_duplicate(office: Office) -> None:
    await office.pay(*CREDITED)
    payment = await office.pay_again(*STUCK, start=60)
    model = ScriptedModel(
        {"action": "search_payments", "within_hours": 24},
        {"action": "get_timeline", "payment": "P2"},
        conclude("duplicate", cite=["E1", "E4"]),
        conclude("stuck"),
    )

    finding = await office.investigate(payment, model)

    assert "within 10 minutes" in model.last_result["error"]
    assert finding is not None
    assert finding.diagnosis.labels == (DiagnosisLabel.STUCK,)


async def test_payment_still_in_time_is_not_sent_to_the_model(office: Office) -> None:
    payment = await office.pay(EventType.DEBITED, EventType.FORWARDED)
    model = ScriptedModel(conclude("stuck"))

    assert await office.investigate(payment, model, now=at(5)) is None
    assert model.conversations == []


async def test_model_that_never_proves_anything_is_stopped(office: Office) -> None:
    payment = await office.pay(*STUCK)
    model = ScriptedModel(conclude("no_fault"))

    with pytest.raises(ModelFailedError):
        await office.investigate(payment, model, or_use_rules=True)

    assert len(model.conversations) == MAX_STEPS


async def test_rules_decide_while_the_model_cannot_be_reached(office: Office) -> None:
    payment = await office.pay(*STUCK)
    model = ScriptedModel(SEARCH, ModelUnavailableError("down"))

    finding = await office.investigate(payment, model, or_use_rules=True)

    assert finding is not None
    assert finding.diagnosis.source == RULE_BASELINE
    assert finding.diagnosis.labels == (DiagnosisLabel.STUCK,)


async def test_model_is_left_alone_for_a_while_after_an_outage(office: Office) -> None:
    payment = await office.pay(*STUCK)
    events: list[Event] = (await load_events(office.session, [payment.id]))[payment.id]
    model = ScriptedModel(ModelUnavailableError("down"), conclude("stuck"))
    time = 0.0
    investigator = Investigator(Model(model), "test-model", office.sessionmaker, clock=lambda: time)

    sources = []
    for moment in (0, OUTAGE_PAUSE_SECONDS - 1, OUTAGE_PAUSE_SECONDS):
        time = moment
        finding = await investigator.investigate_or_use_rules(payment, events, [complaint()], NOW)
        assert finding is not None
        sources.append(finding.diagnosis.source)

    assert sources == [RULE_BASELINE, RULE_BASELINE, "test-model"]
    assert len(model.conversations) == 2


async def test_switching_agents_off_stops_a_running_investigation(
    office: Office, monkeypatch: pytest.MonkeyPatch
) -> None:
    payment = await office.pay(*STUCK)
    model = ScriptedModel(SEARCH, conclude("stuck"))

    async def paused_after_one_answer() -> bool:
        return len(model.conversations) > 0

    monkeypatch.setattr(control, "is_paused", paused_after_one_answer)

    with pytest.raises(control.AgentsPausedError):
        await office.investigate(payment, model)

    assert len(model.conversations) == 1


async def _run_case(office: Office, model: ScriptedModel) -> Case:
    await office.pay(*STUCK)
    case = (await register(office.session, complaint_in())).case
    investigator = Investigator(Model(model), "test-model", office.sessionmaker)
    graph = build_graph(
        office.sessionmaker,
        Model(MockProvider()),
        MockDelivery(),
        InMemorySaver(),
        investigator.investigate_or_use_rules,
    )
    await advance_cases(office.sessionmaker, graph)
    await office.session.refresh(case)
    return case


async def test_case_run_drafts_from_the_finding_and_audits_how_it_was_reached(
    office: Office,
) -> None:
    case = await _run_case(office, ScriptedModel(SEARCH, conclude("stuck", confidence=0.873)))

    assert case.status is CaseStatus.AWAITING_APPROVAL
    draft = (
        await office.session.scalars(select(DraftedAction).where(DraftedAction.case_id == case.id))
    ).one()
    assert draft.diagnosis["source"] == "test-model"
    assert draft.diagnosis["confidence"] == "0.87"
    entry = (
        await office.session.scalars(
            select(AuditEntry).where(AuditEntry.action == "diagnosis.recorded")
        )
    ).one()
    assert [step["action"] for step in entry.detail["trace"]["steps"]] == [
        "search_payments",
        "conclude",
    ]


async def test_case_without_a_proved_finding_goes_to_a_person(office: Office) -> None:
    case = await _run_case(office, ScriptedModel(conclude("no_fault")))

    assert case.status is CaseStatus.MANUAL_HANDLING
