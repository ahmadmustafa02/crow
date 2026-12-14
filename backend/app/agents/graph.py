"""The agent run of one case, as a LangGraph graph.

    investigate -> draft -> verify -> propose -> approval_gate -> execute
                     ^        |                       |              |
                     +--------+ not proved            |              +-> investigate, if the
                                                      |                  payment has changed
                                                      +-> investigate, if rejected

Any step that cannot go on leads to ``hand_over``, which gives the case to a person. If the
payment is still being processed, ``investigate`` ends the run instead and the case stays
under investigation. The runner starts it again once there is something to conclude.

LangGraph saves the state after every step, so a run continues from its last finished
step after a restart. Two things follow. A step may run twice if Crow stops before its
result is saved, so every step that writes must be safe to repeat. And a step that calls
``interrupt()`` starts again from its first line when the run resumes, so
``approval_gate`` only waits and reads; ``propose`` does the writing before it.

The state holds plain JSON values. What was decided is always read from the database.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, Protocol, TypedDict
from uuid import UUID, uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import audit
from app.agents import control
from app.agents.drafting import ReplyWriter, length_problem, missing_facts
from app.agents.grounding import TimelineEvent, describe, verify_grounding
from app.agents.investigator import RULE_BASELINE, Investigate, by_rules
from app.agents.llm import ModelFailedError
from app.agents.phrases import allowed_phrases
from app.agents.policy import looks_like_instructions, tier_triggers
from app.agents.waiting import is_processing
from app.approvals.content import content_hash, payment_fingerprint
from app.approvals.delivery import ReplyDelivery
from app.approvals.execution import execute
from app.correlation.state_machine import in_order
from app.correlation.timeline import load_events
from app.domain.enums import ActionStatus, CaseStatus
from app.models import Case, Complaint, DraftedAction, Event, Payment
from app.schemas import format_case_reference
from app.schemas.diagnosis import Diagnosis
from app.schemas.draft import Draft

# BR-21.
MIN_CONFIDENCE_TO_DRAFT = Decimal("0.60")

# BR-23.
MAX_REDRAFTS = 2

# BR-7.
_DISPUTE_PERIOD = timedelta(days=30)


class RunState(TypedDict, total=False):
    case_id: str
    diagnosis: dict[str, Any]
    payment_fingerprint: str
    """What was known about the payment when it was diagnosed."""
    draft: dict[str, Any]
    written_by: str
    """The model that worded the draft, or the template."""
    action_id: str
    attempts: int
    problems: list[str]
    """Why the last draft was sent back. Empty once a draft passes."""
    failure: str | None
    """Why a person has to take over. Set only when the run cannot go on."""
    is_too_early: bool


type CaseGraph = CompiledStateGraph[RunState, None, RunState, RunState]


class _Step(Protocol):
    def __call__(self, state: RunState) -> Awaitable[RunState]: ...


@dataclass(frozen=True, slots=True)
class CaseFile:
    case: Case
    payment: Payment
    events: list[Event]
    complaints: list[Complaint]
    """Latest first. The reply goes out on the latest complaint's channel."""


def build_graph(
    sessionmaker: async_sessionmaker[AsyncSession],
    writer: ReplyWriter,
    delivery: ReplyDelivery,
    checkpointer: BaseCheckpointSaver[Any],
    investigate: Investigate = by_rules,
) -> CaseGraph:
    run = _Run(sessionmaker, writer, delivery, investigate)
    graph = StateGraph(RunState)
    steps: dict[str, _Step] = {
        "investigate": run.investigate,
        "draft": run.draft,
        "verify": run.verify,
        "propose": run.propose,
        "approval_gate": run.approval_gate,
        "execute": run.execute,
        "hand_over": run.hand_over,
    }
    for name, step in steps.items():
        graph.add_node(name, _controlled(step))
    graph.add_edge(START, "investigate")
    graph.add_conditional_edges("investigate", _after_investigate, ["draft", "hand_over", END])
    graph.add_conditional_edges("draft", _unless_failed("verify"))
    graph.add_conditional_edges("verify", _after_verify)
    graph.add_edge("propose", "approval_gate")
    graph.add_conditional_edges("approval_gate", _after_gate)
    graph.add_conditional_edges("execute", _after_execute, ["investigate", END])
    graph.add_edge("hand_over", END)
    return graph.compile(checkpointer=checkpointer)


def _controlled(step: _Step) -> _Step:
    async def checked(state: RunState) -> RunState:
        await control.check()
        return await step(state)

    return checked


def _unless_failed(following: str) -> Callable[[RunState], str]:
    def route(state: RunState) -> str:
        return "hand_over" if state.get("failure") else following

    return route


def _after_investigate(state: RunState) -> str:
    if state["is_too_early"]:
        return END
    return "hand_over" if state.get("failure") else "draft"


def _after_verify(state: RunState) -> Literal["propose", "draft", "hand_over"]:
    if state.get("failure"):
        return "hand_over"
    return "draft" if state["problems"] else "propose"


def _after_gate(state: RunState) -> Literal["execute", "investigate"]:
    return "investigate" if state["problems"] else "execute"


def _after_execute(state: RunState) -> str:
    return "investigate" if state["problems"] else END


class _Run:
    """The steps. Each takes the state and returns the parts of it that changed."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        writer: ReplyWriter,
        delivery: ReplyDelivery,
        investigate: Investigate,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._writer = writer
        self._delivery = delivery
        self._investigate = investigate

    async def investigate(self, state: RunState) -> RunState:
        async with self._sessionmaker() as session:
            file = await _load(session, state)
        if is_processing(file.payment, datetime.now(UTC)):
            return {"is_too_early": True}
        # Outside the transaction: a model call can take minutes.
        try:
            finding = await self._investigate(
                file.payment, file.events, file.complaints, datetime.now(UTC)
            )
        except ModelFailedError as error:
            return {"is_too_early": False, "failure": str(error)}
        if finding is None:
            return {"is_too_early": False, "failure": "the payment shows no conclusion"}
        diagnosis = finding.diagnosis
        trace = {"trace": finding.trace} if finding.trace else {}
        async with self._sessionmaker.begin() as session:
            await audit.write(
                session,
                actor="agent:investigator",
                action="diagnosis.recorded",
                case_id=file.case.id,
                detail=diagnosis.model_dump() | trace,
            )
        result: RunState = {
            "diagnosis": diagnosis.model_dump(mode="json"),
            "payment_fingerprint": payment_fingerprint(file.payment, file.events),
            "attempts": 0,
            "problems": state.get("problems", []),
            "failure": None,
            "is_too_early": False,
        }
        if diagnosis.confidence < MIN_CONFIDENCE_TO_DRAFT:
            result["failure"] = "the diagnosis is too uncertain to draft from"
        return result

    async def draft(self, state: RunState) -> RunState:
        async with self._sessionmaker() as session:
            file = await _load(session, state)
        diagnosis = Diagnosis.model_validate(state["diagnosis"])
        # Outside the transaction: a model call can take minutes.
        try:
            reply = await self._writer.write(
                label=diagnosis.labels[0],
                channel=file.complaints[0].channel,
                reference=format_case_reference(file.case.number),
                events=file.events,
                problems=state["problems"],
                # The rules made the finding because the model is down: do not wait for it again.
                use_model=diagnosis.source != RULE_BASELINE,
            )
        except ModelFailedError as error:
            return {"failure": str(error)}
        return {
            "draft": reply.draft.model_dump(mode="json"),
            "written_by": reply.written_by,
            "attempts": state["attempts"] + 1,
            # Chosen here and saved with the state, so repeating ``propose`` is harmless.
            "action_id": str(uuid4()),
        }

    async def verify(self, state: RunState) -> RunState:
        draft = Draft.model_validate(state["draft"])
        async with self._sessionmaker.begin() as session:
            file = await _load(session, state)
            timeline: dict[str, TimelineEvent] = {str(event.id): event for event in file.events}
            reference = format_case_reference(file.case.number)
            grounding = verify_grounding(draft, timeline, allowed_phrases(reference))
            problems = list(describe(grounding))
            problems += missing_facts(
                draft,
                label=Diagnosis.model_validate(state["diagnosis"]).labels[0],
                reference=reference,
                events=file.events,
            )
            if not grounding.claims:
                problems.append("It states nothing that the timeline proves")
            if too_long := length_problem(file.complaints[0].channel, draft.text):
                problems.append(too_long)
            await audit.write(
                session,
                actor="agent:verifier",
                action="draft.blocked" if problems else "draft.verified",
                case_id=file.case.id,
                detail={
                    "claims": grounding.claims,
                    "ungrounded": len(grounding.ungrounded),
                    "grounding_rate": grounding.rate,
                },
            )
        if problems and state["attempts"] > MAX_REDRAFTS:
            return {"problems": problems, "failure": "no draft passed the evidence check"}
        return {"problems": problems}

    async def propose(self, state: RunState) -> RunState:
        """Store the verified draft and queue the case for approval."""
        await control.take_draft_slot()
        draft = Draft.model_validate(state["draft"])
        action_id = UUID(state["action_id"])
        async with self._sessionmaker.begin() as session:
            file = await _load(session, state)
            if await session.get(DraftedAction, action_id) is not None:
                return {}
            diagnosis = Diagnosis.model_validate(state["diagnosis"])
            triggers = tier_triggers(
                amount=file.payment.amount,
                confidence=diagnosis.confidence,
                labels=diagnosis.labels,
                recent_disputes=await _other_recent_cases(session, file),
                is_text_flagged=any(
                    looks_like_instructions(complaint.text) for complaint in file.complaints
                ),
            )
            channel = file.complaints[0].channel
            action = DraftedAction(
                id=action_id,
                case_id=file.case.id,
                status=ActionStatus.AWAITING_APPROVAL,
                channel=channel,
                content=draft.text,
                content_hash=content_hash(file.case.id, channel, draft.text),
                sentences=draft.model_dump(mode="json")["sentences"],
                diagnosis=state["diagnosis"],
                grounding_rate=Decimal(1),
                # From the diagnosis, not from now: an event may have arrived since.
                payment_fingerprint=state.get("payment_fingerprint"),
                tier_triggers=[trigger.value for trigger in triggers],
            )
            session.add(action)
            file.case.status = CaseStatus.AWAITING_APPROVAL
            await session.flush()
            await audit.write(
                session,
                actor="agent:drafter",
                action="draft.proposed",
                case_id=file.case.id,
                detail={
                    "action_id": action.id,
                    "content_hash": action.content_hash,
                    "tier": action.tier,
                    "written_by": state.get("written_by"),
                    "tier_triggers": triggers,
                },
            )
        return {}

    async def approval_gate(self, state: RunState) -> RunState:
        """Wait for a person. Only the decision in the database counts, not the resume value."""
        interrupt({"action_id": state["action_id"]})
        async with self._sessionmaker() as session:
            action = await session.get_one(DraftedAction, UUID(state["action_id"]))
        if action.status in (ActionStatus.APPROVED, ActionStatus.SENT):
            return {"problems": []}
        if action.status is ActionStatus.REJECTED:
            return {"problems": ["An officer rejected the previous draft"]}
        raise RuntimeError(f"run resumed while reply {action.id} is {action.status}")

    async def execute(self, state: RunState) -> RunState:
        async with self._sessionmaker.begin() as session:
            is_sent = await execute(session, UUID(state["action_id"]), self._delivery)
        return {"problems": [] if is_sent else ["The payment changed after the previous draft"]}

    async def hand_over(self, state: RunState) -> RunState:
        async with self._sessionmaker.begin() as session:
            await hand_to_person(session, UUID(state["case_id"]), state["failure"] or "unknown")
        return {}


async def hand_to_person(session: AsyncSession, case_id: UUID, reason: str) -> None:
    """End the automatic handling of a case."""
    case = await session.get_one(Case, case_id, with_for_update={"key_share": True})
    if case.status is CaseStatus.MANUAL_HANDLING:
        return
    case.status = CaseStatus.MANUAL_HANDLING
    await session.flush()
    await audit.write(
        session,
        actor="system:agents",
        action="case.handed_over",
        case_id=case.id,
        detail={"reason": reason},
    )


async def _load(session: AsyncSession, state: RunState) -> CaseFile:
    case = await session.get_one(Case, UUID(state["case_id"]))
    if case.payment_id is None:
        raise RuntimeError(f"case {case.id} is not linked to a payment")
    payment = await session.get_one(Payment, case.payment_id)
    events = await load_events(session, [payment.id])
    complaints = await session.scalars(
        select(Complaint)
        .where(Complaint.case_id == case.id)
        .order_by(Complaint.received_at.desc(), Complaint.id)
    )
    return CaseFile(case, payment, in_order(events[payment.id]), list(complaints))


async def _other_recent_cases(session: AsyncSession, file: CaseFile) -> int:
    """Count the customer's other cases of the last 30 days.

    Disputes are not stored yet, so every case counts as one. That can ask for a senior
    approval too often, never too rarely.
    """
    latest = file.complaints[0]
    statement = select(func.count(Complaint.case_id.distinct())).where(
        Complaint.customer_reference == latest.customer_reference,
        Complaint.case_id != file.case.id,
        Complaint.received_at > latest.received_at - _DISPUTE_PERIOD,
    )
    return await session.scalar(statement) or 0
