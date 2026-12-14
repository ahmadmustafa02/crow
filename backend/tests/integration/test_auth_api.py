"""Functional Test 1 of the design specification: sign-in and roles."""

import re
from collections.abc import Awaitable, Callable
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.access import NEEDS, PUBLIC
from app.auth.add_user import add_user
from app.auth.permissions import PERMISSIONS, Permission
from app.auth.rules import IDLE_LIMIT, LOCKOUT, SESSION_LIMIT
from app.domain.enums import Role
from app.models import AuditEntry, User, UserSession
from tests.factories import user as make_user
from tests.integration.conftest import SignInAs

pytestmark = pytest.mark.integration

EMAIL = "hira.javed@kestrelpay.example"
PASSWORD = "kestrel-test-2026"  # noqa: S105

READS = Permission.READ_CASES
DECIDES = Permission.DECIDE_REPLIES
VERIFIES = Permission.VERIFY_AUDIT
EXPORTS = Permission.EXPORT_EVIDENCE
SEES_AGENTS = Permission.SEE_AGENTS
PAUSES = Permission.PAUSE_AGENTS
ANALYSES = Permission.READ_ANALYTICS

PROBES = {"GET /healthz", "GET /readyz"}
OPEN = {
    "POST /auth/sign-in",
    "POST /auth/refresh",
    "POST /auth/sign-out",
    "POST /events",
    "POST /events/batch",
    "POST /complaints",
    "GET /demo/phones/{code}/chat",
    "POST /demo/phones/{code}/payments",
    "POST /demo/phones/{code}/complaints",
}
PROTECTED = {
    "GET /agents/status": SEES_AGENTS,
    "POST /agents/pause": PAUSES,
    "POST /agents/resume": Permission.RESUME_AGENTS,
    "GET /analytics": ANALYSES,
    "GET /audit/verify": VERIFIES,
    "GET /cases": READS,
    "GET /cases/{case_id}": READS,
    "GET /cases/{case_id}/summary": READS,
    "GET /cases/{case_id}/audit": READS,
    "GET /cases/{case_id}/baseline": READS,
    "GET /cases/{case_id}/sla": READS,
    "GET /cases/{case_id}/drafts": READS,
    "GET /cases/{case_id}/evidence-packs": EXPORTS,
    "GET /evidence-packs/{pack_id}": EXPORTS,
    "GET /control-room": READS,
    "POST /control-room/messages/{message_id}/approve": DECIDES,
    "GET /reconciliations": READS,
    "GET /reconciliations/{check_id}": READS,
    "POST /reconciliations": DECIDES,
    "POST /reconciliations/{check_id}/claim": DECIDES,
    "GET /demo": DECIDES,
    "GET /demo/settlement-files/{rail}": DECIDES,
    "GET /demo/traffic": DECIDES,
    "PUT /demo/traffic": DECIDES,
    "POST /demo/phones": DECIDES,
    "GET /demo/phones/{code}": DECIDES,
    "POST /demo/phones/{code}/rounds": DECIDES,
    "GET /payments/{payment_id}/timeline": READS,
    "POST /cases/{case_id}/evidence-packs": EXPORTS,
    "POST /drafts/{draft_id}/approve": DECIDES,
    "POST /drafts/{draft_id}/reject": DECIDES,
}

type SignIn = Callable[..., Awaitable[Response]]


@pytest.fixture
async def hira(session: AsyncSession) -> User:
    return await add_user(
        session, email=EMAIL, name="Hira Javed", role=Role.OFFICER, password=PASSWORD
    )


@pytest.fixture
def sign_in(visitor: AsyncClient) -> SignIn:
    async def send(password: str = PASSWORD, email: str = EMAIL) -> Response:
        return await visitor.post("/auth/sign-in", json={"email": email, "password": password})

    return send


async def _call(client: AsyncClient, operation: str) -> int:
    method, path = operation.split()
    return (await client.request(method, re.sub(r"{\w+}", str(uuid4()), path))).status_code


async def _verify(client: AsyncClient, token: str) -> int:
    response = await client.get("/audit/verify", headers={"Authorization": f"Bearer {token}"})
    return response.status_code


async def test_officer_signs_in(visitor: AsyncClient, sign_in: SignIn, hira: User) -> None:
    response = await sign_in(email=EMAIL.upper())

    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {
        "id": str(hira.id),
        "name": "Hira Javed",
        "email": EMAIL,
        "role": "officer",
    }
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert await _verify(visitor, body["access_token"]) == 200


async def test_failures_look_the_same(sign_in: SignIn, hira: User, session: AsyncSession) -> None:
    wrong_password = await sign_in("wrong")
    unknown_email = await sign_in(email="nobody@kestrelpay.example")
    hira.is_active = False
    await session.flush()
    deactivated = await sign_in()

    assert wrong_password.status_code == 401
    assert {r.text for r in (wrong_password, unknown_email, deactivated)} == {wrong_password.text}


async def test_five_wrong_passwords_lock_the_account(
    sign_in: SignIn, hira: User, session: AsyncSession
) -> None:
    wrong = [await sign_in("wrong") for _ in range(5)]

    locked = await sign_in()

    assert locked.status_code == 401
    assert locked.text == wrong[0].text
    await session.refresh(hira)
    assert hira.locked_until is not None

    hira.locked_until -= LOCKOUT
    await session.flush()
    assert (await sign_in()).status_code == 200


async def test_success_resets_the_count(sign_in: SignIn, hira: User) -> None:
    for _ in range(2):
        for _ in range(4):
            await sign_in("wrong")
        assert (await sign_in()).status_code == 200


async def test_every_attempt_is_audited(sign_in: SignIn, hira: User, session: AsyncSession) -> None:
    await sign_in("wrong")
    await sign_in(email="my-secret-password")
    await sign_in()

    entries = (
        await session.scalars(select(AuditEntry).order_by(AuditEntry.seq.desc()).limit(3))
    ).all()[::-1]
    assert [entry.action for entry in entries] == [
        "user.sign_in_failed",
        "user.sign_in_failed",
        "user.signed_in",
    ]
    assert [entry.detail["ip_address"] for entry in entries] == ["127.0.0.1"] * 3
    assert entries[0].detail["user_id"] == str(hira.id)
    assert entries[1].detail["user_id"] is None
    assert "secret" not in str(entries[1].detail)


async def test_refresh_and_sign_out(visitor: AsyncClient, sign_in: SignIn, hira: User) -> None:
    assert (await visitor.post("/auth/refresh")).status_code == 401
    await sign_in()
    token = (await visitor.post("/auth/refresh")).json()["access_token"]
    assert await _verify(visitor, token) == 200
    cookies = dict(visitor.cookies)

    assert (await visitor.post("/auth/sign-out")).status_code == 204

    assert not visitor.cookies
    assert await _verify(visitor, token) == 401
    visitor.cookies.update(cookies)
    assert (await visitor.post("/auth/refresh")).status_code == 401


@pytest.mark.parametrize(
    ("column", "age"), [("last_active_at", IDLE_LIMIT), ("signed_in_at", SESSION_LIMIT)]
)
@pytest.mark.usefixtures("hira")
async def test_session_ends(
    visitor: AsyncClient, sign_in: SignIn, session: AsyncSession, column: str, age: timedelta
) -> None:
    token = (await sign_in()).json()["access_token"]
    changed = {column: getattr(UserSession, column) - age}
    await session.execute(update(UserSession).values(changed))

    assert await _verify(visitor, token) == 401
    assert (await visitor.post("/auth/refresh")).status_code == 401


async def test_only_real_requests_count_as_activity(
    visitor: AsyncClient, sign_in: SignIn, hira: User, session: AsyncSession
) -> None:
    token = (await sign_in()).json()["access_token"]
    earlier = UserSession.last_active_at - timedelta(minutes=20)
    await session.execute(update(UserSession).values(last_active_at=earlier))
    running = (await session.scalars(select(UserSession))).one()
    await session.refresh(running)
    before = running.last_active_at

    await visitor.post("/auth/refresh")
    await session.refresh(running)
    assert running.last_active_at == before

    await _verify(visitor, token)
    await session.refresh(running)
    assert running.last_active_at > before


async def test_deactivated_user_is_out_at_once(
    visitor: AsyncClient, sign_in: SignIn, hira: User, session: AsyncSession
) -> None:
    token = (await sign_in()).json()["access_token"]
    hira.is_active = False
    await session.flush()

    assert await _verify(visitor, token) == 401


# Not sync: on Windows its database fixture then gets an event loop psycopg cannot use.
async def test_every_endpoint_is_accounted_for(app: FastAPI) -> None:
    operations = {
        f"{method.upper()} {path}"
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }

    assert operations == PROBES | OPEN | PROTECTED.keys()
    assert len(operations) == len(PUBLIC) + len(NEEDS) + len(PROBES)


@pytest.mark.parametrize("operation", PROTECTED)
async def test_visitor_is_refused(visitor: AsyncClient, operation: str) -> None:
    assert await _call(visitor, operation) == 401


@pytest.mark.parametrize("role", Role)
async def test_roles_reach_only_what_they_may(
    visitor: AsyncClient, sign_in_as: SignInAs, role: Role
) -> None:
    await sign_in_as(visitor, make_user(role))

    for operation, permission in PROTECTED.items():
        is_refused = await _call(visitor, operation) == 403
        assert is_refused is (permission not in PERMISSIONS[role]), operation


def test_permission_matrix() -> None:
    assert {
        Role.OFFICER: {READS, DECIDES, VERIFIES, EXPORTS, SEES_AGENTS},
        Role.SENIOR_APPROVER: {READS, DECIDES, VERIFIES, EXPORTS, SEES_AGENTS, PAUSES, ANALYSES},
        Role.COMPLIANCE_MANAGER: {READS, VERIFIES, EXPORTS, SEES_AGENTS, ANALYSES},
        Role.ADMINISTRATOR: {VERIFIES, SEES_AGENTS, PAUSES, Permission.RESUME_AGENTS},
    } == PERMISSIONS


async def test_same_email_cannot_be_added_twice(session: AsyncSession, hira: User) -> None:
    with pytest.raises(ValueError, match="already"):
        await add_user(
            session, email=EMAIL.upper(), name="Hira", role=Role.OFFICER, password=PASSWORD
        )
