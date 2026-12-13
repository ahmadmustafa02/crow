import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.adapters.onelink import OneLinkAdapter
from app.adapters.polling import Poller
from app.adapters.wallet import WalletAdapter
from app.correlation.sweep import flag_stuck
from app.domain.enums import CaseStatus, PaymentState
from app.mocks.complain import complaint_about
from app.mocks.scenario import Records, stuck_transfer
from app.mocks.server import create_app as create_sources
from app.models import AuditEntry, Event, Payment, QuarantinedRecord
from tests.factories import START, at

pytestmark = pytest.mark.integration

ONELINK_URL = "http://sources.test/mock/1link/ibft/status"


@pytest.fixture
def records() -> Records:
    return stuck_transfer(START)


@pytest.fixture
async def sources(records: Records) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=create_sources(records))
    async with httpx.AsyncClient(transport=transport) as client:
        yield client


@pytest.fixture
async def sessionmaker(session: AsyncSession) -> async_sessionmaker[AsyncSession]:
    """Sessions that commit into the test's own transaction, which is rolled back."""
    return async_sessionmaker(
        await session.connection(),
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )


@pytest.fixture
def wallet(sources: httpx.AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]) -> Poller:
    return Poller(WalletAdapter(sources, "http://sources.test/mock/wallet/ledger"), sessionmaker)


@pytest.fixture
def onelink(sources: httpx.AsyncClient, sessionmaker: async_sessionmaker[AsyncSession]) -> Poller:
    return Poller(OneLinkAdapter(sources, ONELINK_URL), sessionmaker)


async def _audited(session: AsyncSession, action: str) -> int:
    statement = select(func.count()).where(AuditEntry.action == action)
    return await session.scalar(statement) or 0


@pytest.mark.parametrize("wallet_first", [True, False])
async def test_two_sources_build_one_stuck_payment(
    session: AsyncSession, wallet: Poller, onelink: Poller, wallet_first: bool
) -> None:
    for poller in (wallet, onelink) if wallet_first else (onelink, wallet):
        await poller.poll()

    payment = (await session.scalars(select(Payment))).one()
    assert payment.state is PaymentState.IN_TRANSIT
    assert await session.scalar(select(func.count()).select_from(Event)) == 3

    # Due 30 minutes after the switch leg, which is 3 seconds after the debit.
    assert await flag_stuck(session, at(30)) == 0
    assert await flag_stuck(session, at(30.05)) == 1


async def test_redelivery_is_stored_and_audited_once(
    session: AsyncSession, wallet: Poller, records: Records
) -> None:
    records.wallet.append(records.wallet[0])

    await wallet.poll()
    await wallet.poll()

    assert await session.scalar(select(func.count()).select_from(Event)) == 1
    assert await _audited(session, "event.ingested") == 1


async def test_unreadable_record_is_quarantined_once(
    session: AsyncSession, sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    bad = '{"transactionId": "1L-1",  "status": "???"}'
    good = json.dumps(stuck_transfer(START).onelink[0])
    transport = httpx.MockTransport(lambda _: httpx.Response(200, text=f"[{bad}, {good}]"))
    async with httpx.AsyncClient(transport=transport) as client:
        poller = Poller(OneLinkAdapter(client, ONELINK_URL), sessionmaker)
        await poller.poll()
        await poller.poll()

    record = (await session.scalars(select(QuarantinedRecord))).one()
    assert record.raw_payload == bad
    assert "status: enum" in record.reason
    assert await _audited(session, "record.quarantined") == 1
    assert await _audited(session, "event.ingested") == 1


async def test_position_moves_on_only_after_a_successful_poll(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    replies = [httpx.Response(400), httpx.Response(200, text="[]"), httpx.Response(200, text="[]")]
    asked: list[str | None] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params.get("since"))
        return replies.pop(0)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        poller = Poller(OneLinkAdapter(client, ONELINK_URL), sessionmaker)
        with pytest.raises(httpx.HTTPStatusError):
            await poller.poll()
        await poller.poll()
        await poller.poll()

    assert asked[:2] == [None, None]
    assert asked[2] is not None
    assert datetime.fromisoformat(asked[2]) < datetime.now(UTC)


async def test_demo_complaint_links_to_the_stuck_payment(
    client: httpx.AsyncClient, wallet: Poller, onelink: Poller, records: Records
) -> None:
    await wallet.poll()
    await onelink.poll()

    response = await client.post("/complaints", json=complaint_about(records.wallet[0], at(120)))

    assert response.status_code == 201
    case = response.json()["case"]
    assert case["status"] == CaseStatus.INVESTIGATING
    assert case["link_score"] == "1.00"
