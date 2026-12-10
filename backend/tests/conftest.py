import pytest

from app.core.config import Environment, Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment=Environment.TEST,
        database_url="postgresql+psycopg://crow:crow@localhost:5432/crow_test",
    )
