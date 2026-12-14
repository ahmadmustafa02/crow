"""Incidents: opening one when a route goes silent, and closing it when it answers again.

Everything here follows from the stored events and the clock. Messages to customers are
written ahead but go out only after a person approved the exact text, like every reply.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import audit
from app.approvals.delivery import ReplyDelivery
from app.db.locks import lock_keys
from app.domain.enums import ComplaintChannel, NoticeKind, PaymentState
from app.models import Incident, IncidentNotice, IncidentPayment, Payment
from app.monitoring.flights import flights_query, read_flights, recent_flights
from app.monitoring.routes import Flight, Route, RouteHealth, read_health

_ACTOR = "system:monitoring"
_LOCK = "incidents"

# After this long a payment counts as stuck on its own (BR-14) and gets its own follow-up.
WINDOW = timedelta(minutes=30)

# If a route has answered for this long, a payment that is still waiting was lost on its own.
_STEADY = timedelta(minutes=2)

# The text is fixed, and true for every customer of any incident, so one approval can cover
# customers who join while the incident lasts.
TEXTS = {
    NoticeKind.DELAY: (
        "Your transfer is delayed because the receiving bank has not answered yet. Please do "
        "not send it again. We will write to you as soon as we have an answer."
    ),
    NoticeKind.ARRIVAL: "Your delayed transfer has now arrived. Thank you for waiting.",
}


class NoticeRefusedError(Exception):
    """The approval was not recorded. The message is safe to show to the user."""


class NoticeNotFoundError(NoticeRefusedError):
    pass


async def watch_routes(
    sessionmaker: async_sessionmaker[AsyncSession], delivery: ReplyDelivery
) -> None:
    """Look at every route once, and bring the incidents up to date."""
    async with sessionmaker.begin() as session:
        await update_incidents(session, delivery, datetime.now(UTC))


async def update_incidents(session: AsyncSession, delivery: ReplyDelivery, now: datetime) -> None:
    await lock_keys(session, [_LOCK])
    health = read_health(await recent_flights(session, now - WINDOW), now)
    running = list(
        await session.scalars(
            select(Incident).where(Incident.recovered_at.is_(None)).order_by(Incident.number)
        )
    )
    for route, state in sorted(health.items()):
        if state.silent_since is not None:
            await _report_silence(session, running, route, state.silent_since, now)
    for incident in running:
        await _add_payments(session, incident, health)
        await _close_if_over(session, incident, health, now)
    await _tell_customers(session, delivery, now)


async def approve(
    session: AsyncSession, notice_id: UUID, user_id: UUID, content_hash: str
) -> IncidentNotice:
    """Approve exactly the text that was shown (BR-28). It goes out with the next look."""
    await lock_keys(session, [_LOCK])
    notice = await session.get(IncidentNotice, notice_id, populate_existing=True)
    if notice is None:
        raise NoticeNotFoundError("message not found")
    if notice.content_hash != content_hash:
        raise NoticeRefusedError("the message has changed since you read it")
    if notice.approved_at is not None:
        raise NoticeRefusedError("the message is already approved")
    incident = await session.get_one(Incident, notice.incident_id)
    if notice.kind is NoticeKind.DELAY and incident.recovered_at is not None:
        raise NoticeRefusedError("the incident is over, so nobody is waiting any more")
    notice.approved_by, notice.approved_at = user_id, datetime.now(UTC)
    await session.flush()
    await audit.write(
        session,
        actor=f"user:{user_id}",
        action="incident.message_approved",
        detail={
            "incident_id": incident.id,
            "kind": notice.kind,
            "content_hash": notice.content_hash,
        },
    )
    return notice


async def incident_flights(session: AsyncSession, incident: Incident) -> list[Flight]:
    members = select(IncidentPayment.payment_id).where(IncidentPayment.incident_id == incident.id)
    return await read_flights(session, flights_query().where(Payment.id.in_(members)))


async def _report_silence(
    session: AsyncSession, running: list[Incident], route: Route, since: datetime, now: datetime
) -> None:
    """Open an incident for a silent route, or add the route to one it belongs to."""
    if any(str(route) in incident.routes for incident in running):
        return
    related = next((incident for incident in running if _is_related(incident, route)), None)
    if related is not None:
        related.routes = [*related.routes, str(route)]
        related.started_at = min(related.started_at, since)
        action, incident = "incident.widened", related
    else:
        incident = Incident(routes=[str(route)], started_at=since, noticed_at=now)
        session.add(incident)
        running.append(incident)
        await session.flush()
        session.add(_notice(incident, NoticeKind.DELAY))
        action = "incident.opened"
    await session.flush()
    await audit.write(
        session,
        actor=_ACTOR,
        action=action,
        detail={"incident_id": incident.id, "routes": incident.routes, "silent_since": since},
    )


def _is_related(incident: Incident, route: Route) -> bool:
    """Two routes that share a bank or a rail and are silent together have one cause."""
    known = [Route.parse(text) for text in incident.routes]
    return any(other.bank == route.bank or other.rail is route.rail for other in known)


async def _add_payments(
    session: AsyncSession, incident: Incident, health: Mapping[Route, RouteHealth]
) -> None:
    overdue = {
        flight.payment_id
        for text in incident.routes
        if (state := health.get(Route.parse(text))) is not None
        for flight in state.overdue
        if flight.sent_at >= incident.started_at
    }
    known = await session.scalars(
        select(IncidentPayment.payment_id).where(IncidentPayment.incident_id == incident.id)
    )
    session.add_all(
        IncidentPayment(incident_id=incident.id, payment_id=payment_id)
        for payment_id in sorted(overdue - set(known))
    )
    await session.flush()


async def _close_if_over(
    session: AsyncSession, incident: Incident, health: Mapping[Route, RouteHealth], now: datetime
) -> None:
    states = [health.get(Route.parse(text)) for text in incident.routes]
    back_since = [_answers_since(state, incident.noticed_at) for state in states]
    if any(moment is None for moment in back_since):
        return
    flights = await incident_flights(session, incident)
    waiting = [flight for flight in flights if flight.answered_at is None]
    is_steady = all(moment <= now - _STEADY for moment in back_since if moment is not None)
    if waiting and not is_steady:
        return
    incident.recovered_at = now
    heard = await session.scalar(
        select(IncidentPayment.payment_id)
        .join(Payment, Payment.id == IncidentPayment.payment_id)
        .where(
            IncidentPayment.incident_id == incident.id,
            IncidentPayment.told_of_delay_at.is_not(None),
            Payment.state == PaymentState.CREDITED,
        )
        .limit(1)
    )
    if heard is not None:
        session.add(_notice(incident, NoticeKind.ARRIVAL))
    await session.flush()
    await audit.write(
        session,
        actor=_ACTOR,
        action="incident.recovered",
        detail={
            "incident_id": incident.id,
            "payments": len(flights),
            "still_unanswered": len(waiting),
        },
    )


def _answers_since(state: RouteHealth | None, noticed_at: datetime) -> datetime | None:
    """When a route first answered again, if it did and still does."""
    if state is None or state.silent_since is not None:
        return None
    return min(
        (
            flight.answered_at
            for flight in state.flights
            if flight.answered_at is not None and flight.answered_at > noticed_at
        ),
        default=None,
    )


async def _tell_customers(session: AsyncSession, delivery: ReplyDelivery, now: datetime) -> None:
    """Send the approved messages to everyone they are for and who has not had them."""
    notices = await session.scalars(
        select(IncidentNotice)
        .join(Incident, Incident.id == IncidentNotice.incident_id)
        .where(
            IncidentNotice.approved_at.is_not(None),
            # The customers of an incident are known when it ends.
            (Incident.recovered_at.is_(None)) | (Incident.recovered_at >= now - WINDOW),
        )
        .order_by(IncidentNotice.created_at)
    )
    for notice in notices.all():
        told = await _deliver(session, delivery, notice, now)
        if told:
            await audit.write(
                session,
                actor=_ACTOR,
                action="incident.customers_told",
                detail={
                    "incident_id": notice.incident_id,
                    "kind": notice.kind,
                    "content_hash": notice.content_hash,
                    "payment_ids": told,
                },
            )


async def _deliver(
    session: AsyncSession, delivery: ReplyDelivery, notice: IncidentNotice, now: datetime
) -> Sequence[UUID]:
    is_delay = notice.kind is NoticeKind.DELAY
    column = IncidentPayment.told_of_delay_at if is_delay else IncidentPayment.told_of_arrival_at
    rows = await session.execute(
        select(IncidentPayment, Payment)
        .join(Payment, Payment.id == IncidentPayment.payment_id)
        .where(
            IncidentPayment.incident_id == notice.incident_id,
            column.is_(None),
            # Say that a transfer is delayed only while it is, and that it arrived only if so.
            Payment.outcome_due_at.is_not(None)
            if is_delay
            else (Payment.state == PaymentState.CREDITED)
            & IncidentPayment.told_of_delay_at.is_not(None),
        )
        .order_by(Payment.first_event_at, Payment.id)
    )
    told = []
    for member, payment in rows:
        await delivery.deliver(
            # One ID for each customer, so the receiver can tell a repeat from a new message.
            uuid5(notice.id, str(payment.id)),
            ComplaintChannel.IN_APP,
            f"KP-CUS-{payment.sender_account}",
            notice.content,
        )
        if is_delay:
            member.told_of_delay_at = now
        else:
            member.told_of_arrival_at = now
        told.append(payment.id)
    await session.flush()
    return told


def _notice(incident: Incident, kind: NoticeKind) -> IncidentNotice:
    content = TEXTS[kind]
    fields = {"incident_id": str(incident.id), "kind": kind.value, "content": content}
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return IncidentNotice(
        incident_id=incident.id,
        kind=kind,
        content=content,
        content_hash=hashlib.sha256(canonical.encode()).hexdigest(),
    )
