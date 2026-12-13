"""Fixtures for tests that need a real PostgreSQL database.

Set ``CROW_TEST_DATABASE_URL`` to a disposable database. The schema is migrated to
``head`` once per session and every test runs inside a transaction that is rolled
back, so tests never see each other's rows.
"""

import os
from collections.abc import AsyncIterator, Iterator

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Environment, Settings, get_settings
from app.db.session import get_session
from app.main import create_app

TEST_DATABASE_URL_ENV = "CROW_TEST_DATABASE_URL"


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get(TEST_DATABASE_URL_ENV)
    if not url:
        pytest.skip(f"{TEST_DATABASE_URL_ENV} is not set")
    return url


@pytest.fixture(scope="session")
def migrated_database(database_url: str) -> Iterator[str]:
    config = Config("alembic.ini")
    # Alembic reads the URL through the application settings.
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("CROW_DATABASE_URL", database_url)
        get_settings.cache_clear()
        try:
            command.upgrade(config, "head")
            yield database_url
            command.downgrade(config, "base")
        finally:
            get_settings.cache_clear()


@pytest.fixture
async def session(migrated_database: str) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(migrated_database)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        async with AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as session:
            yield session
        await transaction.rollback()
    await engine.dispose()


@pytest.fixture
async def sessionmaker(session: AsyncSession) -> async_sessionmaker[AsyncSession]:
    """Sessions that commit into the test's own transaction, which is rolled back."""
    return async_sessionmaker(
        await session.connection(),
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )


@pytest.fixture
async def client(migrated_database: str, session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """An API client whose requests share the test's rolled-back session."""
    app = create_app(Settings(environment=Environment.TEST, database_url=migrated_database))
    app.dependency_overrides[get_session] = lambda: session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
