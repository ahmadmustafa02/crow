"""The rules for passwords, lockout and sessions."""

from datetime import datetime, timedelta

# BR-1. Nobody can change a password yet; when they can, the last five must be refused too.
MIN_PASSWORD_LENGTH = 12

# BR-2.
MAX_FAILED_SIGN_INS = 5
LOCKOUT = timedelta(minutes=15)

# BR-3.
IDLE_LIMIT = timedelta(minutes=30)
SESSION_LIMIT = timedelta(hours=12)


def password_problem(password: str) -> str | None:
    """Explain why a new password is not acceptable, if it is not."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"use at least {MIN_PASSWORD_LENGTH} characters"
    if not any(character.isalpha() for character in password):
        return "use at least one letter"
    if not any(character.isdigit() for character in password):
        return "use at least one digit"
    return None


def is_session_over(signed_in_at: datetime, last_active_at: datetime, now: datetime) -> bool:
    return now - last_active_at >= IDLE_LIMIT or now - signed_in_at >= SESSION_LIMIT
