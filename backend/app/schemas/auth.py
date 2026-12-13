from typing import Annotated
from uuid import UUID

from pydantic import Field, SecretStr, StringConstraints

from app.domain.enums import Role
from app.schemas.base import InputModel, ReadModel


class Credentials(InputModel):
    email: Annotated[str, StringConstraints(min_length=1, max_length=254)]
    password: SecretStr = Field(min_length=1, max_length=128)


class CurrentUser(ReadModel):
    id: UUID
    name: str
    email: str
    role: Role


class AccessToken(ReadModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105  The scheme's name, not a secret.
    expires_in: int = Field(description="Seconds. Use ``POST /auth/refresh`` before it runs out.")
    user: CurrentUser
