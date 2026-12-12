"""Add complaint linking.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12 17:19:28.217666+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "link_candidates",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("score", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column("signals", postgresql.ARRAY(sa.String(length=16)), nullable=False),
        sa.CheckConstraint("score BETWEEN 0 AND 1", name=op.f("ck_link_candidates_score_range")),
        sa.ForeignKeyConstraint(
            ["case_id"], ["cases.id"], name=op.f("fk_link_candidates_case_id_cases")
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"], name=op.f("fk_link_candidates_payment_id_payments")
        ),
        sa.PrimaryKeyConstraint("case_id", "payment_id", name=op.f("pk_link_candidates")),
    )
    op.create_index(
        op.f("ix_link_candidates_payment_id"), "link_candidates", ["payment_id"], unique=False
    )
    op.add_column("complaints", sa.Column("transaction_date", sa.Date(), nullable=True))
    op.create_index(
        op.f("ix_payments_first_event_at"), "payments", ["first_event_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_payments_first_event_at"), table_name="payments")
    op.drop_column("complaints", "transaction_date")
    op.drop_index(op.f("ix_link_candidates_payment_id"), table_name="link_candidates")
    op.drop_table("link_candidates")
