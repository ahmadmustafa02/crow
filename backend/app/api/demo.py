"""The live demo. Off unless ``CROW_DEMO`` is set.

It stands in for what is outside Crow: the payment systems, whose records it makes up, and the
customer's app, which attaches the receipt to a complaint. From there everything is Crow itself.

The customer's app runs on a real phone that opened the officer's code, or on the officer's own
screen. Both use the endpoints below.
"""

from datetime import UTC, datetime, timedelta
from random import SystemRandom
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases.intake import register
from app.correlation.ingest import ingest
from app.correlation.rules import PAKISTAN_TIME
from app.correlation.timeline import load_events
from app.db.session import SessionDep
from app.domain.enums import ActionStatus, ComplaintChannel, EventType, Rail, SlaCategory
from app.models import DraftedAction, Payment
from app.monitoring.routes import Route
from app.reconciliation.checks import read_payments
from app.reconciliation.claim import RAIL_NAMES
from app.reconciliation.settlement_file import write_file
from app.schemas import Case, ComplaintIn
from app.schemas.control_room import SilencedRoute, TrafficChange, TrafficStatus
from app.schemas.demo import (
    DemoChat,
    DemoMessageIn,
    DemoPayment,
    DemoPaymentIn,
    DemoPhone,
    DemoStatus,
)
from app.schemas.reconciliation import SettlementFileOut
from app.simulator.live import live_payment
from app.simulator.phones import Phone, Phones, Round
from app.simulator.settlement import FEWEST_PAYMENTS, make_lines
from app.simulator.traffic import Traffic

router = APIRouter(prefix="/demo", tags=["demo"])

_DAYS_SEARCHED = 14


@router.get("")
async def get_demo_status(request: Request) -> DemoStatus:
    """Return whether the demo is switched on."""
    return DemoStatus(is_enabled=request.app.state.has_demo)


def _find_phone(code: str, request: Request) -> Phone:
    _require_demo(request)
    phones: Phones = request.app.state.demo_phones
    phone = phones.find(code)
    if phone is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="this code is no longer valid")
    return phone


PhoneDep = Annotated[Phone, Depends(_find_phone)]


@router.post("/phones", status_code=status.HTTP_201_CREATED)
async def add_phone(request: Request) -> DemoPhone:
    """Make a code that a phone can open to be the customer."""
    _require_demo(request)
    phones: Phones = request.app.state.demo_phones
    return _describe(phones.add())


@router.get("/phones/{code}")
async def get_phone(phone: PhoneDep) -> DemoPhone:
    """Return what has happened on a phone, for the officer's screen."""
    return _describe(phone)


@router.post("/phones/{code}/rounds")
async def start_round(phone: PhoneDep) -> DemoPhone:
    """Start again with a new payment on the same phone."""
    async with phone.lock:
        phone.round = Round()
        return _describe(phone)


@router.get("/phones/{code}/chat")
async def get_chat(phone: PhoneDep, session: SessionDep) -> DemoChat:
    """Return what the customer sees. Asking for it is also how a phone connects."""
    phone.is_open = True
    return await _chat(phone, session)


@router.post("/phones/{code}/payments", status_code=status.HTTP_201_CREATED)
async def pay_from_phone(
    payment_in: DemoPaymentIn, phone: PhoneDep, session: SessionDep
) -> DemoChat:
    """Make this round's payment."""
    async with phone.lock:
        if phone.round.payment is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="this payment is already made")
        payment = await _pay(session, payment_in)
        # Before the officer's screen can see it and ask for its records.
        await session.commit()
        phone.round.payment, phone.round.problem = payment, payment_in.problem
        return await _chat(phone, session)


@router.post("/phones/{code}/complaints", status_code=status.HTTP_201_CREATED)
async def complain_from_phone(
    message_in: DemoMessageIn, phone: PhoneDep, session: SessionDep
) -> DemoChat:
    """Complain about this round's payment."""
    async with phone.lock:
        if phone.round.payment is None:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="make a payment first")
        if phone.round.case_id is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, detail="the complaint is already sent")
        case = await _complain(session, phone.round.payment.payment_id, message_in.text)
        await session.commit()
        phone.round.case_id, phone.round.text = case.id, message_in.text
        return await _chat(phone, session)


@router.get("/traffic")
async def get_traffic(request: Request) -> TrafficStatus:
    """Return whether payments are being made up, and which banks were told to be silent."""
    _require_demo(request)
    return _describe_traffic(request.app.state.demo_traffic)


@router.put("/traffic")
async def change_traffic(change: TrafficChange, request: Request) -> TrafficStatus:
    """Start or stop the stream of payments, and choose which routes give no answers.

    Crow is not told. It only sees the records, and in them that answers are missing.
    """
    _require_demo(request)
    traffic: Traffic = request.app.state.demo_traffic
    if change.is_running:
        traffic.start(datetime.now(UTC))
        traffic.silence(frozenset(Route(item.rail, item.bank) for item in change.silenced))
    else:
        traffic.stop()
    return _describe_traffic(traffic)


@router.get("/settlement-files/{rail}")
async def get_settlement_file(
    rail: Rail, request: Request, session: SessionDep
) -> SettlementFileOut:
    """Make the file that a rail would send for our latest busy day, with mistakes in it."""
    _require_demo(request)
    if rail not in RAIL_NAMES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="this rail sends no file")
    today = datetime.now(PAKISTAN_TIME).date()
    for days_ago in range(1, _DAYS_SEARCHED + 1):
        day = today - timedelta(days=days_ago)
        payments = await read_payments(session, rail, day)
        if sum(one.is_of_the_day and one.has_arrived for one in payments) < FEWEST_PAYMENTS:
            continue
        return SettlementFileOut(
            file_name=f"{RAIL_NAMES[rail].lower()}-settlement-{day.isoformat()}.csv",
            content=write_file(rail, make_lines(payments, SystemRandom())),
        )
    raise HTTPException(status.HTTP_409_CONFLICT, detail="no finished day has enough payments yet")


def _describe_traffic(traffic: Traffic) -> TrafficStatus:
    return TrafficStatus(
        is_running=traffic.is_running,
        stops_at=traffic.stops_at,
        silenced=[
            SilencedRoute(rail=route.rail, bank=route.bank) for route in sorted(traffic.silenced)
        ],
    )


def _describe(phone: Phone) -> DemoPhone:
    return DemoPhone(
        code=phone.code,
        is_open=phone.is_open,
        payment=phone.round.payment,
        problem=phone.round.problem,
        text=phone.round.text,
        case_id=phone.round.case_id,
    )


async def _chat(phone: Phone, session: AsyncSession) -> DemoChat:
    reply = phone.round.case_id and await session.scalar(
        select(DraftedAction.content)
        .where(DraftedAction.case_id == phone.round.case_id)
        .where(DraftedAction.status == ActionStatus.SENT)
    )
    return DemoChat(payment=phone.round.payment, text=phone.round.text, reply=reply or None)


async def _pay(session: AsyncSession, payment_in: DemoPaymentIn) -> DemoPayment:
    events, debit_id = live_payment(
        amount=payment_in.amount,
        bank=payment_in.bank,
        problem=payment_in.problem,
        now=datetime.now(UTC),
    )
    stored = [result.event for result in await ingest(session, events)]
    debit = next(event for event in stored if event.source_event_id == debit_id)
    if debit.payment_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="try again with another payment")
    return DemoPayment(
        payment_id=debit.payment_id,
        amount=debit.amount,
        bank=payment_in.bank,
        paid_at=debit.occurred_at,
        sender_account=debit.sender_account,
        reference=debit.rrn or "",
        records=len(stored),
    )


async def _complain(session: AsyncSession, payment_id: UUID, text: str) -> Case:
    payment = await session.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="payment not found")
    events = (await load_events(session, [payment.id]))[payment.id]
    debit = next(event for event in events if event.event_type is EventType.DEBITED)
    result = await register(
        session,
        ComplaintIn(
            external_id=f"DEMO-{uuid4().hex[:12]}",
            customer_reference=f"KP-CUS-{debit.sender_account}",
            channel=ComplaintChannel.WHATSAPP,
            received_at=datetime.now(UTC),
            sla_category=SlaCategory.CATEGORY_B,
            text=text,
            amount=debit.amount,
            transaction_at=debit.occurred_at,
            sender_account=debit.sender_account,
            beneficiary_account=debit.beneficiary_account,
            counterparty_institution=debit.beneficiary_institution,
            reference=debit.rrn,
        ),
    )
    return Case.model_validate(result.case)


def _require_demo(request: Request) -> None:
    if not request.app.state.has_demo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="the demo is switched off")
