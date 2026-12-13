"""Signing in and out."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from app.auth import sessions
from app.auth.rules import SESSION_LIMIT
from app.auth.tokens import ACCESS_TOKEN_LIFETIME, issue_access_token
from app.db.session import SessionDep
from app.models import User
from app.schemas.auth import AccessToken, Credentials, CurrentUser

REFRESH_COOKIE = "crow_refresh"

# One message for every failure. It must not tell which accounts exist (BR-2), and it has
# to mention that an account can be unavailable (FR-M1.6).
_REFUSED = "The email or password is wrong, or the account is unavailable."

router = APIRouter(prefix="/auth", tags=["auth"])

_UNAUTHORISED: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"description": "Not signed in"}
}


@router.post("/sign-in", responses=_UNAUTHORISED, response_model=AccessToken)
async def sign_in(
    credentials: Credentials, request: Request, response: Response, session: SessionDep
) -> AccessToken | JSONResponse:
    """Start a session. The refresh token is set as a cookie that scripts cannot read."""
    signed_in = await sessions.sign_in(
        session,
        credentials.email,
        credentials.password.get_secret_value(),
        request.client.host if request.client else None,
    )
    if signed_in is None:
        # Returned, not raised: an exception would roll back the count of failed attempts.
        return JSONResponse({"detail": _REFUSED}, status.HTTP_401_UNAUTHORIZED)
    response.set_cookie(
        REFRESH_COOKIE,
        signed_in.refresh_token,
        max_age=int(SESSION_LIMIT.total_seconds()),
        httponly=True,
        secure=request.app.state.has_secure_cookies,
        samesite="strict",
    )
    return _access_token(request, signed_in.session_id, signed_in.user)


@router.post("/refresh", responses=_UNAUTHORISED)
async def refresh(request: Request, session: SessionDep) -> AccessToken:
    """Issue a new access token for the session in the cookie."""
    token = request.cookies.get(REFRESH_COOKIE)
    found = await sessions.find_by_refresh_token(session, token) if token else None
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="sign in first")
    running, user = found
    return _access_token(request, running.id, user)


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out(request: Request, response: Response, session: SessionDep) -> None:
    """End the session in the cookie, if there is one."""
    if token := request.cookies.get(REFRESH_COOKIE):
        await sessions.sign_out(session, token)
    response.delete_cookie(REFRESH_COOKIE)


def _access_token(request: Request, session_id: UUID, user: User) -> AccessToken:
    return AccessToken(
        access_token=issue_access_token(session_id, request.app.state.token_secret),
        expires_in=int(ACCESS_TOKEN_LIFETIME.total_seconds()),
        user=CurrentUser.model_validate(user),
    )
