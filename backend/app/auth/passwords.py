"""Hashing passwords with Argon2id."""

import asyncio
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


async def matches(password_hash: str | None, password: str) -> bool:
    """Check a password. Without a hash the answer is no, but it takes just as long.

    Otherwise the response time would tell which accounts exist.
    """
    return await asyncio.to_thread(_matches, password_hash, password)


def _matches(password_hash: str | None, password: str) -> bool:
    try:
        is_match = _hasher.verify(password_hash or _unused_hash(), password)
    except (VerificationError, InvalidHashError):
        return False
    return is_match and password_hash is not None


@lru_cache
def _unused_hash() -> str:
    return _hasher.hash("no account has this password")
