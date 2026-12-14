"""Everything the control room shows, worked out when asked."""

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import NoticeKind, PaymentState, Rail
from app.models import (
    Case,
    Complaint,
    Incident,
    IncidentNotice,
    IncidentPayment,
    Payment,
    User,
)
from app.monitoring.flights import recent_flights
from app.monitoring.incidents import WINDOW, incident_flights
from app.monitoring.routes import LONGEST_LIMIT, Flight, Route, RouteHealth, read_health
from app.schemas.control_room import (
    ControlRoom,
    IncidentStatus,
    MovingPayment,
    Notice,
    RouteStatus,
    Volume,
)

# Shown also while nobody sends them anything, so the map does not change shape.
BANKS = ("HBL", "UBL", "MCB", "MEEZAN", "ALFALAH")
RAILS = (Rail.ONELINK_IBFT, Rail.RAAST)

_ANSWERS_SHOWN = 16
_PAST_SHOWN = 4
_VOLUME_PERIOD = timedelta(seconds=10)
_VOLUMES = 60

# A payment is drawn for a moment after its answer, so that it can be seen to arrive.
_STILL_MOVING = timedelta(seconds=10)

# How long the end of an incident stays on the screen.
_STILL_SHOWN = timedelta(minutes=10)


async def read_control_room(session: AsyncSession, now: datetime) -> ControlRoom:
    flights = await recent_flights(session, now - WINDOW)
    health = read_health(flights, now)
    incidents = list(
        await session.scalars(
            select(Incident).order_by(Incident.number.desc()).limit(_PAST_SHOWN + 1)
        )
    )
    shown = _most_important(incidents, now)
    return ControlRoom(
        now=now,
        routes=_describe_routes(health),
        moving=[
            MovingPayment(
                id=flight.payment_id,
                rail=flight.route.rail,
                bank=flight.route.bank,
                amount=flight.amount,
                sent_at=flight.sent_at,
                answered_at=flight.answered_at,
            )
            for flight in sorted(flights, key=lambda flight: flight.sent_at)
            if flight.answered_at is None or flight.answered_at >= now - _STILL_MOVING
        ],
        per_minute=sum(flight.sent_at >= now - timedelta(minutes=1) for flight in flights),
        volumes=_count_volumes(health.values(), now),
        incident=await _describe(session, shown) if shown else None,
        past=[
            await _describe(session, incident)
            for incident in incidents
            if incident is not shown and incident.recovered_at is not None
        ][:_PAST_SHOWN],
    )


def _most_important(incidents: Sequence[Incident], now: datetime) -> Incident | None:
    """The oldest one still running, or else one that has only just ended."""
    running = [incident for incident in incidents if incident.recovered_at is None]
    if running:
        return running[-1]
    latest = next(iter(incidents), None)
    if latest and latest.recovered_at and latest.recovered_at >= now - _STILL_SHOWN:
        return latest
    return None


def _describe_routes(health: Mapping[Route, RouteHealth]) -> list[RouteStatus]:
    others = sorted({route.bank for route in health} - set(BANKS))
    routes = [Route(rail, bank) for bank in (*BANKS, *others) for rail in RAILS]
    return [_describe_route(route, health.get(route)) for route in routes]


def _describe_route(route: Route, state: RouteHealth | None) -> RouteStatus:
    if state is None:
        return RouteStatus(
            rail=route.rail,
            bank=route.bank,
            is_silent=False,
            usual_seconds=None,
            limit_seconds=LONGEST_LIMIT.total_seconds(),
            last_answers=[],
        )
    overdue = {flight.payment_id for flight in state.overdue}
    return RouteStatus(
        rail=route.rail,
        bank=route.bank,
        is_silent=state.silent_since is not None,
        usual_seconds=state.usual.total_seconds() if state.usual else None,
        limit_seconds=state.limit.total_seconds(),
        last_answers=[
            flight.answered_at is not None
            for flight in state.flights
            if flight.answered_at is not None or flight.payment_id in overdue
        ][-_ANSWERS_SHOWN:],
    )


def _count_volumes(states: Iterable[RouteHealth], now: datetime) -> list[Volume]:
    """Count the payments of the last minutes in short periods, by how they went."""
    seconds = int(_VOLUME_PERIOD.total_seconds())
    last = int(now.timestamp()) // seconds
    counts = {period: [0, 0, 0] for period in range(last - _VOLUMES + 1, last + 1)}
    for state in states:
        overdue = {flight.payment_id for flight in state.overdue}
        for flight in state.flights:
            count = counts.get(int(flight.sent_at.timestamp()) // seconds)
            if count is not None:
                count[_outcome(flight, state, is_overdue=flight.payment_id in overdue)] += 1
    return [
        Volume(
            starts_at=datetime.fromtimestamp(period * seconds, tz=now.tzinfo),
            answered=answered,
            waiting=waiting,
            late=late,
        )
        for period, (answered, waiting, late) in counts.items()
    ]


def _outcome(flight: Flight, state: RouteHealth, *, is_overdue: bool) -> int:
    if is_overdue:
        return 1
    is_late = flight.answered_at is not None and flight.answered_at - flight.sent_at > state.limit
    return 2 if is_late else 0


async def _describe(session: AsyncSession, incident: Incident) -> IncidentStatus:
    flights = await incident_flights(session, incident)
    members = IncidentPayment.incident_id == incident.id
    is_credited = Payment.state == PaymentState.CREDITED
    arrived, told_of_delay, told_of_arrival, to_tell_of_arrival = (
        await session.execute(
            select(
                func.count().filter(is_credited),
                func.count(IncidentPayment.told_of_delay_at),
                func.count(IncidentPayment.told_of_arrival_at),
                func.count().filter(is_credited, IncidentPayment.told_of_delay_at.is_not(None)),
            )
            .select_from(IncidentPayment)
            .join(Payment, Payment.id == IncidentPayment.payment_id)
            .where(members)
        )
    ).one()
    complaints, first_complaint_at = (
        await session.execute(
            select(func.count(), func.min(Complaint.received_at))
            .select_from(Complaint)
            .join(Case, Case.id == Complaint.case_id)
            .join(IncidentPayment, IncidentPayment.payment_id == Case.payment_id)
            .where(members)
        )
    ).one()
    waiting = [flight for flight in flights if flight.answered_at is None]
    recipients = {
        # Whom it was sent to once it is approved, and before that whom it would be sent to.
        (NoticeKind.DELAY, True): told_of_delay,
        (NoticeKind.DELAY, False): len(waiting),
        (NoticeKind.ARRIVAL, True): told_of_arrival,
        (NoticeKind.ARRIVAL, False): to_tell_of_arrival,
    }
    notices = await session.execute(
        select(IncidentNotice, User.name)
        .outerjoin(User, User.id == IncidentNotice.approved_by)
        .where(IncidentNotice.incident_id == incident.id)
        .order_by(IncidentNotice.created_at, IncidentNotice.kind.desc())
    )
    routes = [Route.parse(text) for text in incident.routes]
    rails = [rail for rail in RAILS if any(route.rail is rail for route in routes)]
    banks = list(dict.fromkeys(route.bank for route in routes))
    return IncidentStatus(
        id=incident.id,
        reference=f"INC-{incident.number:04d}",
        rails=rails,
        banks=banks,
        is_whole_bank=len(banks) == 1 and len(rails) == len(RAILS),
        is_whole_rail=len(rails) == 1 and set(banks) >= set(BANKS),
        started_at=incident.started_at,
        noticed_at=incident.noticed_at,
        answering_since=min(
            (
                flight.answered_at
                for flight in flights
                if flight.answered_at is not None and flight.answered_at > incident.noticed_at
            ),
            default=None,
        ),
        recovered_at=incident.recovered_at,
        payments=len(flights),
        waiting=len(waiting),
        waiting_amount=int(sum(flight.amount for flight in waiting)),
        amount=int(sum(flight.amount for flight in flights)),
        arrived=arrived,
        not_arrived=len(flights) - len(waiting) - arrived,
        complaints=complaints,
        first_complaint_at=first_complaint_at,
        notices=[
            Notice(
                id=notice.id,
                kind=notice.kind,
                content=notice.content,
                content_hash=notice.content_hash,
                approved_at=notice.approved_at,
                approved_by=name,
                recipients=recipients[notice.kind, notice.approved_at is not None],
            )
            for notice, name in notices
        ],
    )
