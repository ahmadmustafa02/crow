from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from pydantic import SecretStr, ValidationError

from app.auth.tokens import issue_access_token, read_access_token
from app.core.config import Environment, Settings

SECRET = SecretStr("a" * 32)
URL = "postgresql+psycopg://crow@localhost/crow"


def _encode(secret: str = "a" * 32, algorithm: str = "HS256", **claims: object) -> str:
    valid = {"sid": str(uuid4()), "exp": datetime.now(UTC) + timedelta(minutes=1)}
    return jwt.encode(valid | claims, secret, algorithm=algorithm)


def test_token_names_its_session() -> None:
    session_id = uuid4()

    assert read_access_token(issue_access_token(session_id, SECRET), SECRET) == session_id


@pytest.mark.parametrize(
    "token",
    [
        "nonsense",
        _encode(secret="b" * 32),
        _encode(exp=datetime.now(UTC) - timedelta(seconds=1)),
        _encode(sid="not-a-uuid"),
        _encode(sid=7),
        _encode(secret="", algorithm="none"),
    ],
)
def test_invalid_token_is_refused(token: str) -> None:
    assert read_access_token(token, SECRET) is None


def test_production_needs_its_own_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CROW_TOKEN_SECRET", raising=False)
    with pytest.raises(ValidationError, match="CROW_TOKEN_SECRET"):
        Settings(environment=Environment.PRODUCTION, database_url=URL)

    Settings(
        environment=Environment.PRODUCTION,
        database_url=URL,
        token_secret=SECRET,
        redis_url="redis://redis:6379/0",
    )


def test_production_needs_redis_for_the_agent_switch() -> None:
    with pytest.raises(ValidationError, match="CROW_REDIS_URL"):
        Settings(environment=Environment.PRODUCTION, database_url=URL, token_secret=SECRET)
