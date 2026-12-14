"""The live demo. Off unless ``CROW_DEMO`` is set.

It stands in for what is outside Crow: the payment systems, whose records it makes up, and the
customer's app, which attaches the receipt to a complaint. From there everything is Crow itself.
"""

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, status

from app.cases.intake import register
from app.correlation.ingest import ingest
from app.correlation.timeline import load_events
from app.db.session import SessionDep
from app.domain.enums import ComplaintChannel, EventType, SlaCategory
from app.models import Payment
from app.schemas import Case, ComplaintIn
from app.schemas.demo import DemoComplaintIn, DemoPayment, DemoPaymentIn, DemoStatus
from app.simulator.live import live_payment

router = APIRouter(prefix="/demo", tags=["demo"])


@router.get("")
async def get_demo_status(request: Request) -> DemoStatus:
    """Return whether the demo is switched on."""
    return DemoStatus(is_enabled=request.app.state.has_demo)


@router.post("/payments", status_code=status.HTTP_201_CREATED)
async def make_payment(
    payment_in: DemoPaymentIn, request: Request, session: SessionDep
) -> DemoPayment:
    """Make up a payment with the chosen problem and deliver its records to Crow."""
    _require_demo(request)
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


@router.post("/complaints", status_code=status.HTTP_201_CREATED)
async def send_complaint(
    complaint_in: DemoComplaintIn, request: Request, session: SessionDep
) -> Case:
    """Complain about a payment in the customer's own words, with its receipt attached."""
    _require_demo(request)
    payment = await session.get(Payment, complaint_in.payment_id)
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
            text=complaint_in.text,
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
