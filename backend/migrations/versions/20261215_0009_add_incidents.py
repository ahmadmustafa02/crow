"""Add incidents.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-15 00:10:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "routes",
            postgresql.ARRAY(sa.String(length=64)),
            nullable=False,
            comment="The silent routes, each as rail:bank.",
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="When the first payment without an answer was sent.",
        ),
        sa.Column("noticed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recovered_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("cardinality(routes) > 0", name=op.f("ck_incidents_has_routes")),
        sa.CheckConstraint(
            "noticed_at >= started_at", name=op.f("ck_incidents_noticed_after_start")
        ),
        sa.CheckConstraint(
            "recovered_at >= noticed_at", name=op.f("ck_incidents_recovered_after_notice")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incidents")),
        sa.UniqueConstraint("number", name=op.f("uq_incidents_number")),
    )
    op.create_index(op.f("ix_incidents_noticed_at"), "incidents", ["noticed_at"], unique=False)
    op.create_table(
        "incident_payments",
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("told_of_delay_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("told_of_arrival_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "told_of_arrival_at IS NULL OR told_of_delay_at IS NOT NULL",
            name=op.f("ck_incident_payments_delay_first"),
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name=op.f("fk_incident_payments_incident_id_incidents"),
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"], name=op.f("fk_incident_payments_payment_id_payments")
        ),
        sa.PrimaryKeyConstraint("incident_id", "payment_id", name=op.f("pk_incident_payments")),
    )
    op.create_index(
        op.f("ix_incident_payments_payment_id"), "incident_payments", ["payment_id"], unique=False
    )
    op.create_table(
        "incident_notices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "delay",
                "arrival",
                name="notice_kind",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(approved_by IS NULL) = (approved_at IS NULL)",
            name=op.f("ck_incident_notices_approved_by_someone"),
        ),
        sa.CheckConstraint(
            "content_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_incident_notices_content_hash_hex")
        ),
        sa.ForeignKeyConstraint(
            ["approved_by"], ["users.id"], name=op.f("fk_incident_notices_approved_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name=op.f("fk_incident_notices_incident_id_incidents"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incident_notices")),
        sa.UniqueConstraint(
            "incident_id", "kind", name=op.f("uq_incident_notices_incident_id_kind")
        ),
    )


def downgrade() -> None:
    op.drop_table("incident_notices")
    op.drop_index(op.f("ix_incident_payments_payment_id"), table_name="incident_payments")
    op.drop_table("incident_payments")
    op.drop_index(op.f("ix_incidents_noticed_at"), table_name="incidents")
    op.drop_table("incidents")
