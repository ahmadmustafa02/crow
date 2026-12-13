from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cases.intake import register
from app.correlation.ingest import ingest
from app.correlation.linking import retry_links
from app.domain.enums import CaseStatus, EventType
from app.models import AuditEntry, Case, Complaint
from app.schemas import ComplaintIn
from app.sla.deadlines import deadline_for
from tests.factories import START, complaint_in, event_in

pytestmark = pytest.mark.integration


def _json(complaint: ComplaintIn) -> dict[str, Any]:
    return complaint.model_dump(mode="json")


async def _status(session: AsyncSession, case: Case) -> CaseStatus:
    await session.refresh(case)
    return case.status


async def _actions(session: AsyncSession) -> list[str]:
    entries = select(AuditEntry.action).where(AuditEntry.case_id.is_not(None))
    return list(await session.scalars(entries.order_by(AuditEntry.seq)))


async def test_complaint_opens_a_case_linked_to_its_payment(
    client: AsyncClient, session: AsyncSession
) -> None:
    [debit] = await ingest(session, [event_in(EventType.DEBITED)])

    response = await client.post("/complaints", json=_json(complaint_in()))

    assert response.status_code == 201
    body = response.json()
    assert body["is_new"] is True
    assert body["case"]["status"] == "investigating"
    assert body["case"]["payment_id"] == str(debit.event.payment_id)
    assert Decimal(body["case"]["link_score"]) == Decimal("1.00")
    assert await _actions(session) == ["case.created", "case.linked"]


async def test_ambiguous_complaint_lists_ranked_candidates(
    client: AsyncClient, session: AsyncSession
) -> None:
    await ingest(
        session,
        [
            event_in(EventType.DEBITED, minutes, rrn=rrn)
            for minutes, rrn in ((180, "634412340003"), (0, "634412340001"), (60, "634412340002"))
        ],
    )
    registered = await client.post("/complaints", json=_json(complaint_in()))

    response = await client.get(f"/cases/{registered.json()['case']['id']}")

    assert response.status_code == 200
    body = response.json()
    assert body["reference"].startswith("CRW-")
    assert body["status"] == "awaiting_link_review"
    assert body["payment_id"] is None
    assert len(body["complaints"]) == 1
    scores = [Decimal(candidate["score"]) for candidate in body["link_candidates"]]
    assert scores == [Decimal("1.00"), Decimal("1.00"), Decimal("0.80")]


async def test_resubmitted_complaint_changes_nothing(
    client: AsyncClient, session: AsyncSession
) -> None:
    complaint = _json(complaint_in(external_id="INTAKE-1"))

    first = await client.post("/complaints", json=complaint)
    second = await client.post("/complaints", json=complaint)

    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json() == first.json() | {"is_new": False}
    assert await session.scalar(select(func.count()).select_from(Complaint)) == 1


async def test_repeat_complaint_joins_the_open_case(session: AsyncSession) -> None:
    first = await register(session, complaint_in())

    second = await register(session, complaint_in(received_at=START + timedelta(days=2)))

    assert second.case is first.case
    assert await _actions(session) == ["case.created", "case.unlinked", "complaint.attached"]


async def test_case_is_received_when_its_earliest_complaint_was(session: AsyncSession) -> None:
    first = await register(session, complaint_in(received_at=START + timedelta(days=2)))

    await register(session, complaint_in(received_at=START + timedelta(days=1)))
    await register(session, complaint_in(received_at=START + timedelta(days=3)))

    assert first.case.received_at == START + timedelta(days=1)
    assert first.case.deadline_at == deadline_for(
        first.case.sla_category, START + timedelta(days=1)
    )


async def test_new_case_has_its_deadline(client: AsyncClient) -> None:
    complaint = complaint_in()

    case = (await client.post("/complaints", json=_json(complaint))).json()["case"]
    sla = (await client.get(f"/cases/{case['id']}/sla")).json()

    deadline = deadline_for(complaint.sla_category, complaint.received_at)
    assert datetime.fromisoformat(case["deadline_at"]) == deadline
    assert datetime.fromisoformat(sla["deadline_at"]) == deadline
    assert sla["band"] == "breached"


@pytest.mark.parametrize(
    "difference",
    [
        {"customer_reference": "CUS-999999"},
        {"amount": Decimal("100.00")},
        {"amount": None},
        {"transaction_at": START - timedelta(days=8)},
        {"beneficiary_account": "PK36UBLX0000009999999999"},
    ],
)
async def test_different_complaint_opens_its_own_case(
    session: AsyncSession, difference: dict[str, Any]
) -> None:
    first = await register(session, complaint_in())

    second = await register(session, complaint_in(**difference))

    assert second.case is not first.case


async def test_same_amount_sent_twice_opens_two_cases(session: AsyncSession) -> None:
    await ingest(
        session,
        [event_in(EventType.DEBITED, 0), event_in(EventType.DEBITED, 24 * 60, rrn="634412340002")],
    )
    vague = {"beneficiary_account": None}

    first = await register(session, complaint_in(**vague))
    second = await register(
        session,
        complaint_in(
            **vague,
            transaction_at=START + timedelta(days=1),
            received_at=START + timedelta(days=2),
        ),
    )

    assert second.case is not first.case
    assert first.case.payment_id is not None
    assert second.case.payment_id is not None
    assert second.case.payment_id != first.case.payment_id


async def test_complaint_does_not_join_a_review_of_other_payments(session: AsyncSession) -> None:
    await ingest(
        session,
        [
            event_in(EventType.DEBITED, 0, rrn="634412340001"),
            event_in(EventType.DEBITED, 60, rrn="634412340002"),
            event_in(EventType.DEBITED, 2 * 24 * 60, rrn="634412340003"),
        ],
    )
    in_review = await register(session, complaint_in())
    assert in_review.case.status is CaseStatus.AWAITING_LINK_REVIEW

    clear = await register(
        session,
        complaint_in(
            transaction_at=START + timedelta(days=2), received_at=START + timedelta(days=3)
        ),
    )

    assert clear.case is not in_review.case
    assert clear.case.status is CaseStatus.INVESTIGATING


async def test_complaint_after_resolution_opens_a_new_case(session: AsyncSession) -> None:
    first = await register(session, complaint_in())
    first.case.status = CaseStatus.RESOLVED
    await session.flush()

    second = await register(session, complaint_in())

    assert second.case is not first.case


async def test_vague_repeat_does_not_weaken_the_link_review(session: AsyncSession) -> None:
    await ingest(session, [event_in(EventType.DEBITED)])
    first = await register(session, complaint_in(transaction_at=None))
    vague = {"sender_account": None, "beneficiary_account": None, "transaction_at": None}

    await register(session, complaint_in(**vague, counterparty_institution=None))

    assert first.case.status is CaseStatus.AWAITING_LINK_REVIEW


async def test_payment_outside_the_lookback_is_not_linked(session: AsyncSession) -> None:
    await ingest(session, [event_in(EventType.DEBITED)])

    late = await register(session, complaint_in(received_at=START + timedelta(days=7, minutes=1)))
    early = await register(
        session,
        complaint_in(customer_reference="CUS-2", received_at=START - timedelta(minutes=1)),
    )

    assert late.case.status is CaseStatus.UNLINKED
    assert early.case.status is CaseStatus.UNLINKED


async def test_unlinked_case_links_once_its_payment_arrives(session: AsyncSession) -> None:
    case = (await register(session, complaint_in())).case
    await session.commit()
    sessionmaker = async_sessionmaker(
        await session.connection(), join_transaction_mode="create_savepoint"
    )

    await retry_links(sessionmaker)
    assert await _status(session, case) is CaseStatus.UNLINKED

    await ingest(session, [event_in(EventType.DEBITED)])
    await session.commit()
    await retry_links(sessionmaker)
    assert await _status(session, case) is CaseStatus.INVESTIGATING
    assert case.payment_id is not None
    assert await _actions(session) == ["case.created", "case.unlinked", "case.linked"]


async def test_case_in_review_links_once_its_payment_arrives(session: AsyncSession) -> None:
    # Same sender, amount and time as the complaint, but another beneficiary.
    other: dict[str, Any] = {
        "beneficiary_account": "PK36HABB0000009999999999",
        "rrn": "999999999999",
    }
    await ingest(session, [event_in(EventType.DEBITED, **other)])
    case = (await register(session, complaint_in())).case
    assert case.status is CaseStatus.AWAITING_LINK_REVIEW

    [right] = await ingest(session, [event_in(EventType.DEBITED, 5)])
    await session.commit()
    await retry_links(
        async_sessionmaker(await session.connection(), join_transaction_mode="create_savepoint")
    )

    assert await _status(session, case) is CaseStatus.INVESTIGATING
    assert case.payment_id == right.event.payment_id


async def test_unknown_case_is_not_found(client: AsyncClient) -> None:
    assert (await client.get(f"/cases/{uuid4()}")).status_code == 404


async def test_baseline_labels_the_linked_payment(
    client: AsyncClient, session: AsyncSession
) -> None:
    await ingest(session, [event_in(EventType.DEBITED, 0), event_in(EventType.FORWARDED, 1)])
    case = (await register(session, complaint_in())).case

    response = await client.get(f"/cases/{case.id}/baseline")

    assert response.status_code == 200
    assert response.json()["label"] == "stuck"


async def test_unlinked_case_has_no_baseline(client: AsyncClient, session: AsyncSession) -> None:
    case = (await register(session, complaint_in())).case

    assert (await client.get(f"/cases/{case.id}/baseline")).status_code == 409
