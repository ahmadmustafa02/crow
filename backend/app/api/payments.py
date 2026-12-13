"""Correlated payments and their timelines."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from app.correlation.state_machine import replay
from app.correlation.timeline import load_events
from app.db.session import SessionDep
from app.models import Payment
from app.schemas import PaymentTimeline

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get(
    "/{payment_id}/timeline",
    responses={status.HTTP_404_NOT_FOUND: {"description": "Payment not found"}},
)
async def get_timeline(payment_id: UUID, session: SessionDep) -> PaymentTimeline:
    """Return a payment with every event that touched it, in source-time order."""
    payment = await session.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="payment not found")
    events = await load_events(session, [payment_id])
    return PaymentTimeline.model_validate(
        {"payment": payment, "steps": replay(payment.rail, events[payment_id])}
    )
