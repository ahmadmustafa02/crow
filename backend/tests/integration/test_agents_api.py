from collections.abc import Awaitable, Callable

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import control
from app.db.session import get_session
from app.domain.enums import Role
from app.models import AuditEntry
from tests.factories import user as make_user
from tests.integration.conftest import SignInAs

pytestmark = pytest.mark.integration

type AsRole = Callable[[Role], Awaitable[AsyncClient]]


@pytest.fixture
def as_role(app: FastAPI, session: AsyncSession, visitor: AsyncClient, sign_in_as: SignInAs):  # type: ignore[no-untyped-def]
    app.dependency_overrides[get_session] = lambda: session

    async def sign_in(role: Role) -> AsyncClient:
        await sign_in_as(visitor, make_user(role))
        return visitor

    return sign_in


async def test_senior_pauses_and_only_an_administrator_resumes(
    redis: Redis,
    as_role: AsRole,
    session: AsyncSession,
) -> None:
    senior = await as_role(Role.SENIOR_APPROVER)
    paused = await senior.post("/agents/pause", json={"reason": "drafts look wrong"})

    assert paused.status_code == 200
    assert paused.json()["is_paused"] is True
    assert paused.json()["reason"] == "drafts look wrong"
    assert await control.is_paused() is True
    assert (await senior.post("/agents/resume", json={"reason": "fine"})).status_code == 403

    admin = await as_role(Role.ADMINISTRATOR)
    resumed = await admin.post("/agents/resume", json={"reason": "provider fixed"})

    assert resumed.json()["is_paused"] is False
    assert (await admin.get("/agents/status")).json()["changed_by"].startswith("user:")
    actions = await session.scalars(
        select(AuditEntry.action)
        .where(AuditEntry.action.startswith("agents."))
        .order_by(AuditEntry.seq)
    )
    assert list(actions) == ["agents.paused", "agents.resumed"]


async def test_pausing_needs_a_reason(redis: Redis, as_role: AsRole) -> None:
    admin = await as_role(Role.ADMINISTRATOR)

    assert (await admin.post("/agents/pause", json={"reason": ""})).status_code == 422
    assert await control.is_paused() is False


async def test_switch_without_redis_is_refused(as_role: AsRole) -> None:
    admin = await as_role(Role.ADMINISTRATOR)

    assert (await admin.post("/agents/pause", json={"reason": "stop"})).status_code == 503
