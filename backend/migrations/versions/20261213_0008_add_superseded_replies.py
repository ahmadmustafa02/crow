"""Add superseded replies.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-13 14:40:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS_CHECK = "ck_drafted_actions_action_status"
_STATUSES = "'awaiting_approval', 'awaiting_senior_approval', 'approved', 'rejected', 'sent'"


def upgrade() -> None:
    # Null for replies drafted before this. They count as outdated, so they are written again.
    op.add_column(
        "drafted_actions",
        sa.Column(
            "payment_fingerprint",
            sa.String(length=64),
            nullable=True,
            comment="Identifies what was known about the payment when the reply was drafted.",
        ),
    )
    op.create_check_constraint(
        op.f("ck_drafted_actions_payment_fingerprint_hex"),
        "drafted_actions",
        "payment_fingerprint ~ '^[0-9a-f]{64}$'",
    )
    op.drop_constraint(op.f(_STATUS_CHECK), "drafted_actions")
    op.create_check_constraint(
        op.f(_STATUS_CHECK), "drafted_actions", f"status IN ({_STATUSES}, 'superseded')"
    )


def downgrade() -> None:
    # The nearest older status: neither was sent, and both were followed by a new draft.
    op.execute("UPDATE drafted_actions SET status = 'rejected' WHERE status = 'superseded'")
    op.drop_constraint(op.f(_STATUS_CHECK), "drafted_actions")
    op.create_check_constraint(op.f(_STATUS_CHECK), "drafted_actions", f"status IN ({_STATUSES})")
    op.drop_constraint(op.f("ck_drafted_actions_payment_fingerprint_hex"), "drafted_actions")
    op.drop_column("drafted_actions", "payment_fingerprint")
