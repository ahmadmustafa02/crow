"""Add correlation results.

Records how each event was matched to its payment and when a payment becomes stuck.
The new event columns are required and have no default, because an event stored before
this revision was never correlated; load events again if any exist.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12 17:06:20.870775+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "events",
        sa.Column(
            "correlation_outcome",
            sa.Enum(
                "new_timeline",
                "attached",
                "in_review",
                name="correlation_outcome",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
    )
    op.add_column(
        "events", sa.Column("correlation_score", sa.Numeric(precision=3, scale=2), nullable=True)
    )
    op.add_column(
        "events",
        sa.Column("correlation_signals", postgresql.ARRAY(sa.String(length=16)), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_events_payment_unless_in_review"),
        "events",
        "(correlation_outcome = 'in_review') = (payment_id IS NULL)",
    )
    op.add_column(
        "payments",
        sa.Column("has_anomaly", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "payments",
        sa.Column(
            "outcome_due_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the payment becomes stuck if nothing changes. Null once it has an outcome.",
        ),
    )
    op.drop_index(
        "ix_payments_open_first_event_at",
        table_name="payments",
        postgresql_where=sa.text("state IN ('sent', 'in_transit')"),
    )
    op.create_index(op.f("ix_payments_end_to_end_id"), "payments", ["end_to_end_id"], unique=False)
    op.create_index(
        "ix_payments_unflagged_outcome_due_at",
        "payments",
        ["outcome_due_at"],
        unique=False,
        postgresql_where=sa.text("outcome_due_at IS NOT NULL AND NOT is_stuck"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_payments_unflagged_outcome_due_at",
        table_name="payments",
        postgresql_where=sa.text("outcome_due_at IS NOT NULL AND NOT is_stuck"),
    )
    op.drop_index(op.f("ix_payments_end_to_end_id"), table_name="payments")
    op.create_index(
        "ix_payments_open_first_event_at",
        "payments",
        ["first_event_at"],
        unique=False,
        postgresql_where=sa.text("state IN ('sent', 'in_transit')"),
    )
    op.drop_column("payments", "outcome_due_at")
    op.drop_column("payments", "has_anomaly")
    op.drop_constraint(op.f("ck_events_payment_unless_in_review"), "events", type_="check")
    op.drop_column("events", "correlation_signals")
    op.drop_column("events", "correlation_score")
    op.drop_column("events", "correlation_outcome")
