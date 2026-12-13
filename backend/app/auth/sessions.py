"""Signing in and out, and recognising who is signed in."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.auth import passwords
from app.auth.rules import LOCKOUT, MAX_FAILED_SIGN_INS, is_session_over
from app.models import User, UserSession

# Saves a write on most requests. A session can end this much early, never late.
_ACTIVITY_PRECISION = timedelta(minutes=1)


@dataclass(frozen=True, slots=True)
class SignedIn:
    user: User
    session_id: UUID
    refresh_token: str


async def sign_in(
    session: AsyncSession, email: str, password: str, ip_address: str | None
) -> SignedIn | None:
    """Start a session, or return ``None`` without saying why.

    The caller must commit either way: a failed attempt counts towards the lockout.
    """
    # The row lock makes simultaneous guesses count one by one.
    user = await session.scalar(
        select(User).where(User.email == email.strip().lower()).with_for_update(key_share=True)
    )
    now = datetime.now(UTC)
    is_locked = user is not None and user.locked_until is not None and user.locked_until > now
    # While locked the password is not looked at, so guessing on is pointless (BR-2).
    is_open = user is not None and user.is_active and not is_locked
    is_match = await passwords.matches(user.password_hash if user and is_open else None, password)

    if user is None or not is_match:
        if user is not None and is_open:
            _count_failure(user, now)
            await session.flush()
        await audit.write(
            session,
            actor="system:auth",
            action="user.sign_in_failed",
            # What was typed is left out when it is no account: it could be a password.
            detail={
                "user_id": user.id if user else None,
                "ip_address": ip_address,
                "is_locked": user is not None
                and user.locked_until is not None
                and user.locked_until > now,
            },
        )
        return None

    user.failed_sign_ins = 0
    user.locked_until = None
    refresh_token = secrets.token_urlsafe(32)
    started = UserSession(
        user_id=user.id,
        refresh_token_hash=_digest(refresh_token),
        signed_in_at=now,
        last_active_at=now,
    )
    session.add(started)
    await session.flush()
    await audit.write(
        session,
        actor=f"user:{user.id}",
        action="user.signed_in",
        detail={"ip_address": ip_address},
    )
    return SignedIn(user, started.id, refresh_token)


async def find_by_refresh_token(
    session: AsyncSession, refresh_token: str
) -> tuple[UserSession, User] | None:
    """Return the running session a refresh token belongs to.

    This does not count as activity: the console refreshes by itself.
    """
    return await _running(session, UserSession.refresh_token_hash == _digest(refresh_token))


async def find_active_user(session: AsyncSession, session_id: UUID) -> User | None:
    """Return who a session belongs to if it is still running, and note the activity."""
    found = await _running(session, UserSession.id == session_id)
    if found is None:
        return None
    running, user = found
    now = datetime.now(UTC)
    if now - running.last_active_at >= _ACTIVITY_PRECISION:
        running.last_active_at = now
    return user


async def sign_out(session: AsyncSession, refresh_token: str) -> None:
    """End a session. Its access tokens stop working at once."""
    found = await find_by_refresh_token(session, refresh_token)
    if found is None:
        return
    running, user = found
    running.signed_out_at = datetime.now(UTC)
    await session.flush()
    await audit.write(session, actor=f"user:{user.id}", action="user.signed_out")


async def _running(
    session: AsyncSession, condition: ColumnElement[bool]
) -> tuple[UserSession, User] | None:
    row = (
        await session.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(condition, UserSession.signed_out_at.is_(None), User.is_active)
        )
    ).one_or_none()
    if row is None:
        return None
    running, user = row
    if is_session_over(running.signed_in_at, running.last_active_at, datetime.now(UTC)):
        return None
    return running, user


def _count_failure(user: User, now: datetime) -> None:
    user.failed_sign_ins += 1
    if user.failed_sign_ins >= MAX_FAILED_SIGN_INS:
        user.failed_sign_ins = 0
        user.locked_until = now + LOCKOUT


def _digest(refresh_token: str) -> str:
    return hashlib.sha256(refresh_token.encode()).hexdigest()
