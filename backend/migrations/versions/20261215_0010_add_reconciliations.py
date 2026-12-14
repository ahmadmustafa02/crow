"""Add reconciliations.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-15 00:50:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reconciliations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "rail",
            sa.Enum(
                "onelink_ibft",
                "raast",
                "wallet",
                name="rail",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("day", sa.Date(), nullable=False, comment="In Pakistan time."),
        sa.Column("file_name", sa.String(length=200), nullable=False),
        sa.Column("file_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "payments", sa.Integer(), nullable=False, comment="Compared, whichever side had them."
        ),
        sa.Column("agreed", sa.Integer(), nullable=False),
        sa.Column(
            "amount",
            sa.Numeric(precision=17, scale=2),
            nullable=False,
            comment="Of the day's payments that arrived, by our own records.",
        ),
        sa.Column("checked_by", sa.Uuid(), nullable=False),
        sa.Column(
            "checked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "claim",
            sa.Text(),
            nullable=True,
            comment="The message to the rail. Null if there is nothing to claim.",
        ),
        sa.Column("claim_hash", sa.String(length=64), nullable=True),
        sa.Column("claimed_by", sa.Uuid(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "file_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_reconciliations_file_hash_hex")
        ),
        sa.CheckConstraint(
            "(claimed_by IS NULL) = (claimed_at IS NULL)",
            name=op.f("ck_reconciliations_claimed_by_someone"),
        ),
        sa.CheckConstraint(
            "agreed BETWEEN 0 AND payments", name=op.f("ck_reconciliations_agreed_range")
        ),
        sa.CheckConstraint(
            "claimed_at IS NULL OR claim_hash IS NOT NULL",
            name=op.f("ck_reconciliations_claimed_something"),
        ),
        sa.ForeignKeyConstraint(
            ["checked_by"], ["users.id"], name=op.f("fk_reconciliations_checked_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["claimed_by"], ["users.id"], name=op.f("fk_reconciliations_claimed_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reconciliations")),
        sa.UniqueConstraint("number", name=op.f("uq_reconciliations_number")),
    )
    op.create_index(
        op.f("ix_reconciliations_rail_day"), "reconciliations", ["rail", "day"], unique=False
    )
    op.create_table(
        "reconciliation_differences",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reconciliation_id", sa.Uuid(), nullable=False),
        sa.Column(
            "position",
            sa.Integer(),
            nullable=False,
            comment="Its place among the compared payments, by time and from 0.",
        ),
        sa.Column(
            "kind",
            sa.Enum(
                "missing",
                "unknown",
                "paid_twice",
                "wrong_amount",
                "refunded",
                "found",
                name="difference_kind",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("reference", sa.String(length=35), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("bank", sa.String(length=32), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("our_amount", sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column("file_amount", sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column(
            "gap",
            sa.Numeric(precision=15, scale=2),
            nullable=False,
            comment="The money that is off.",
        ),
        sa.Column(
            "claimed_in", sa.Uuid(), nullable=True, comment="The check whose claim reported it."
        ),
        sa.CheckConstraint("gap >= 0", name=op.f("ck_reconciliation_differences_gap_not_negative")),
        sa.CheckConstraint(
            "our_amount IS NOT NULL OR file_amount IS NOT NULL",
            name=op.f("ck_reconciliation_differences_known_to_someone"),
        ),
        sa.ForeignKeyConstraint(
            ["claimed_in"],
            ["reconciliations.id"],
            name=op.f("fk_reconciliation_differences_claimed_in_reconciliations"),
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_reconciliation_differences_payment_id_payments"),
        ),
        sa.ForeignKeyConstraint(
            ["reconciliation_id"],
            ["reconciliations.id"],
            name=op.f("fk_reconciliation_differences_reconciliation_id_reconciliations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reconciliation_differences")),
    )
    op.create_index(
        op.f("ix_reconciliation_differences_claimed_in"),
        "reconciliation_differences",
        ["claimed_in"],
        unique=False,
    )
    op.create_index(
        op.f("ix_reconciliation_differences_payment_id"),
        "reconciliation_differences",
        ["payment_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_reconciliation_differences_reconciliation_id_position"),
        "reconciliation_differences",
        ["reconciliation_id", "position"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_reconciliation_differences_reconciliation_id_position"),
        table_name="reconciliation_differences",
    )
    op.drop_index(
        op.f("ix_reconciliation_differences_payment_id"), table_name="reconciliation_differences"
    )
    op.drop_index(
        op.f("ix_reconciliation_differences_claimed_in"), table_name="reconciliation_differences"
    )
    op.drop_table("reconciliation_differences")
    op.drop_index(op.f("ix_reconciliations_rail_day"), table_name="reconciliations")
    op.drop_table("reconciliations")
