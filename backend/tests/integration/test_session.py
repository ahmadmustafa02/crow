"""Request-scoped sessions commit before the response is sent."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Environment, Settings
from app.db.session import SessionDep
from app.domain.enums import EventType, Rail, SourceSystem
from app.main import create_app
from app.models import Event

pytestmark = pytest.mark.integration


@pytest.fixture
async def app(migrated_database: str) -> AsyncIterator[FastAPI]:
    app = create_app(Settings(environment=Environment.TEST, database_url=migrated_database))
    async with app.router.lifespan_context(app):
        yield app


async def test_readiness_reports_ok(app: FastAPI) -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/readyz")

    assert response.status_code == 200


async def test_failed_commit_is_reported_as_an_error(app: FastAPI) -> None:
    @app.post("/test/commit-fails", status_code=201)
    async def add_invalid_event(session: SessionDep) -> None:
        # Not flushed here, so the INSERT, and its CHECK violation, happen at commit.
        session.add(
            Event(
                source_system=SourceSystem.WALLET_LEDGER,
                source_event_id="WL-commit-fails",
                rail=Rail.WALLET,
                event_type=EventType.DEBITED,
                occurred_at=datetime(2026, 12, 10, 9, 0, tzinfo=UTC),
                amount=Decimal("100.00"),
                sender_account="03001234567",
                sender_institution="JAZZCASH",
                raw_payload="{}",
                raw_payload_sha256="0" * 64,
            )
        )

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/test/commit-fails")

    assert response.status_code == 500
