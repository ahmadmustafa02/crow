"""The signed-in user, as found by :func:`app.api.access.authorise`."""

from typing import Annotated

from fastapi import Depends, Request

from app.models import User


def _current_user(request: Request) -> User:
    user: User = request.state.user
    return user


CurrentUserDep = Annotated[User, Depends(_current_user)]
