"""Transaction-scoped advisory locks keyed by strings.

Row locks need care too: always pass ``key_share=True`` to ``with_for_update()``. Inserting
a row that references another takes a share lock on the referenced row, which a plain
``FOR UPDATE`` blocks. Linking a complaint to a payment could then deadlock with an event
being added to that payment. ``FOR NO KEY UPDATE`` still excludes every other writer.
"""

import hashlib
from collections.abc import Iterable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# First key of the two-key lock form. It keeps these locks apart from single-key locks,
# such as the audit chain's.
_NAMESPACE = 0x0C40


async def lock_keys(session: AsyncSession, keys: Iterable[str]) -> None:
    """Take an exclusive lock on every key until the transaction ends.

    Call this once per transaction with all the keys it needs. Locks are taken in one
    global order, so transactions with overlapping keys wait for each other instead of
    deadlocking. Different keys may share a lock, which costs a wait and nothing else.
    """
    for lock_id in sorted({_lock_id(key) for key in keys}):
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:namespace, :lock_id)"),
            {"namespace": _NAMESPACE, "lock_id": lock_id},
        )


def _lock_id(key: str) -> int:
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:4], signed=True)
