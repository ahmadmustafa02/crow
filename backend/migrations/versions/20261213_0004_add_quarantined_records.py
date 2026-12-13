"""Add quarantined records.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13 11:37:14.988673+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quarantined_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "source_system",
            sa.Enum(
                "wallet_ledger",
                "onelink",
                "raast",
                name="source_system",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("raw_payload", sa.Text(), nullable=False),
        sa.Column("raw_payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "raw_payload_sha256 = encode(sha256(convert_to(raw_payload, 'UTF8')), 'hex')",
            name=op.f("ck_quarantined_records_raw_payload_sha256_matches"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quarantined_records")),
        sa.UniqueConstraint(
            "source_system",
            "raw_payload_sha256",
            name=op.f("uq_quarantined_records_source_system_raw_payload_sha256"),
        ),
    )


def downgrade() -> None:
    op.drop_table("quarantined_records")
