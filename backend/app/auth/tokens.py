"""Access tokens: short-lived JWTs that name a session."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from pydantic import SecretStr

ACCESS_TOKEN_LIFETIME = timedelta(minutes=5)

_ALGORITHM = "HS256"


def issue_access_token(session_id: UUID, secret: SecretStr) -> str:
    now = datetime.now(UTC)
    claims = {"sid": str(session_id), "iat": now, "exp": now + ACCESS_TOKEN_LIFETIME}
    return jwt.encode(claims, secret.get_secret_value(), algorithm=_ALGORITHM)


def read_access_token(token: str, secret: SecretStr) -> UUID | None:
    """Return the session a token was issued for, or ``None`` if it is not valid now."""
    try:
        claims = jwt.decode(
            token,
            secret.get_secret_value(),
            algorithms=[_ALGORITHM],
            options={"require": ["sid", "exp"]},
        )
        return UUID(claims["sid"])
    except (jwt.InvalidTokenError, ValueError, AttributeError):
        return None
