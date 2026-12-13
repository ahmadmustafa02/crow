"""Add drafted actions and approvals.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13 12:03:46.413152+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # LangGraph creates and migrates its own tables in here when the service starts.
    op.execute("CREATE SCHEMA agent_runs")
    op.create_table(
        "drafted_actions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "awaiting_approval",
                "awaiting_senior_approval",
                "approved",
                "rejected",
                "sent",
                name="action_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "channel",
            sa.Enum(
                "whatsapp",
                "in_app",
                "sms",
                "email",
                "phone",
                "branch",
                name="complaint_channel",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "sentences",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The content sentence by sentence, with the events that prove each.",
        ),
        sa.Column(
            "diagnosis",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The diagnosis the reply was written from.",
        ),
        sa.Column("grounding_rate", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column(
            "tier_triggers",
            postgresql.ARRAY(sa.String(length=32)),
            nullable=False,
            comment="Why a senior approval is needed. Empty for tier 1.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "content_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_drafted_actions_content_hash_hex")
        ),
        sa.CheckConstraint("grounding_rate = 1", name=op.f("ck_drafted_actions_fully_grounded")),
        sa.ForeignKeyConstraint(
            ["case_id"], ["cases.id"], name=op.f("fk_drafted_actions_case_id_cases")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_drafted_actions")),
    )
    op.create_index(
        op.f("ix_drafted_actions_case_id_created_at"),
        "drafted_actions",
        ["case_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_drafted_actions_undecided_per_case",
        "drafted_actions",
        ["case_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('awaiting_approval', 'awaiting_senior_approval')"),
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("action_id", sa.Uuid(), nullable=False),
        sa.Column("approver_id", sa.Uuid(), nullable=False),
        sa.Column(
            "decision",
            sa.Enum(
                "approve",
                "reject",
                name="approval_decision",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "reason",
            sa.Enum(
                "wrong_diagnosis",
                "inaccurate_facts",
                "inappropriate_tone",
                "missing_information",
                "other",
                name="rejection_reason",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=True,
        ),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(decision = 'reject') = (reason IS NOT NULL)",
            name=op.f("ck_approvals_reason_if_rejected"),
        ),
        sa.ForeignKeyConstraint(
            ["action_id"],
            ["drafted_actions.id"],
            name=op.f("fk_approvals_action_id_drafted_actions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approvals")),
        sa.UniqueConstraint(
            "action_id", "approver_id", name=op.f("uq_approvals_action_id_approver_id")
        ),
    )


def downgrade() -> None:
    op.drop_table("approvals")
    op.drop_index(
        "uq_drafted_actions_undecided_per_case",
        table_name="drafted_actions",
        postgresql_where=sa.text("status IN ('awaiting_approval', 'awaiting_senior_approval')"),
    )
    op.drop_index(op.f("ix_drafted_actions_case_id_created_at"), table_name="drafted_actions")
    op.drop_table("drafted_actions")
    op.execute("DROP SCHEMA agent_runs CASCADE")
