"""Add someone who can sign in: ``python -m app.auth.add_user EMAIL NAME ROLE``.

The password is asked for, or read from standard input when that is not a terminal. It is
never an argument, because arguments are visible to other programs.
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.auth.passwords import hash_password
from app.auth.rules import password_problem
from app.core.config import get_settings
from app.db.session import create_engine, create_sessionmaker
from app.domain.enums import Role
from app.models import User


async def add_user(
    session: AsyncSession, *, email: str, name: str, role: Role, password: str
) -> User:
    """Create an account, or raise :class:`ValueError` saying why not."""
    if problem := password_problem(password):
        raise ValueError(f"password: {problem}")
    email = email.strip().lower()
    if "@" not in email:
        raise ValueError("that is not an email address")
    if await session.scalar(select(User.id).where(User.email == email)) is not None:
        raise ValueError("this email address already has an account")
    user = User(email=email, name=name, role=role, password_hash=await hash_password(password))
    session.add(user)
    await session.flush()
    await audit.write(
        session,
        actor="system:command_line",
        action="user.created",
        detail={"user_id": user.id, "role": role},
    )
    return user


async def _run(email: str, name: str, role: Role, password: str) -> None:
    engine = create_engine(get_settings())
    try:
        async with create_sessionmaker(engine).begin() as session:
            await add_user(session, email=email, name=name, role=role, password=password)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Add someone who can sign in.")
    parser.add_argument("email")
    parser.add_argument("name")
    parser.add_argument("role", type=Role, choices=list(Role))
    args = parser.parse_args()
    if sys.stdin.isatty():
        password = getpass.getpass("Password: ")
    else:
        password = sys.stdin.readline().rstrip("\n")
    # psycopg's async mode cannot run on Windows' default Proactor event loop.
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    try:
        asyncio.run(_run(args.email, args.name, args.role, password), loop_factory=loop_factory)
    except ValueError as error:
        sys.exit(str(error))
    print(f"Added {args.email} as {args.role}.")


if __name__ == "__main__":
    main()
