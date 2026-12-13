"""Create core tables.

Creates payments, cases, events, complaints and the audit log, plus the triggers
that make the audit log append-only and event raw payloads immutable.

Revision ID: 0001
Revises:
Create Date: 2026-12-10 18:28:42.217374+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Triggers apply to every role, including the table owner. The owner or a superuser can
# still disable them, which is exactly the tampering the audit hash chain exists to detect.
_PROTECTION_TRIGGERS_SQL = """
CREATE FUNCTION reject_audit_log_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only: % is not permitted', TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER audit_log_append_only
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION reject_audit_log_change();

CREATE TRIGGER audit_log_no_truncate
    BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION reject_audit_log_change();

CREATE FUNCTION reject_event_raw_payload_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'event raw payloads are immutable: % is not permitted', TG_OP
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TRIGGER events_raw_payload_immutable
    BEFORE UPDATE OF raw_payload, raw_payload_sha256 OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION reject_event_raw_payload_change();

CREATE TRIGGER events_no_truncate
    BEFORE TRUNCATE ON events
    FOR EACH STATEMENT EXECUTE FUNCTION reject_event_raw_payload_change();
"""

_DROP_PROTECTION_TRIGGERS_SQL = """
DROP TRIGGER events_no_truncate ON events;
DROP TRIGGER events_raw_payload_immutable ON events;
DROP FUNCTION reject_event_raw_payload_change();
DROP TRIGGER audit_log_no_truncate ON audit_log;
DROP TRIGGER audit_log_append_only ON audit_log;
DROP FUNCTION reject_audit_log_change();
"""


def _create_protection_triggers() -> None:
    op.execute(_PROTECTION_TRIGGERS_SQL)


def _drop_protection_triggers() -> None:
    op.execute(_DROP_PROTECTION_TRIGGERS_SQL)


def upgrade() -> None:
    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column(
            "state",
            sa.Enum(
                "sent",
                "in_transit",
                "credited",
                "failed",
                "reversed",
                name="payment_state",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="PKR", nullable=False),
        sa.Column("sender_account", sa.String(length=34), nullable=False),
        sa.Column("sender_institution", sa.String(length=32), nullable=False),
        sa.Column("beneficiary_account", sa.String(length=34), nullable=True),
        sa.Column("beneficiary_institution", sa.String(length=32), nullable=True),
        sa.Column("rrn", sa.String(length=12), nullable=True),
        sa.Column("stan", sa.String(length=6), nullable=True),
        sa.Column("end_to_end_id", sa.String(length=35), nullable=True),
        sa.Column("is_stuck", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_duplicate", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "has_amount_mismatch", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("first_event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payments_amount_positive")),
        sa.CheckConstraint(
            "last_event_at >= first_event_at", name=op.f("ck_payments_event_window_ordered")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payments")),
    )
    op.create_index(
        "ix_payments_open_first_event_at",
        "payments",
        ["first_event_at"],
        unique=False,
        postgresql_where=sa.text("state IN ('sent', 'in_transit')"),
    )
    op.create_index(op.f("ix_payments_rrn"), "payments", ["rrn"], unique=False)
    op.create_index(
        op.f("ix_payments_sender_account_first_event_at"),
        "payments",
        ["sender_account", "first_event_at"],
        unique=False,
    )
    op.create_index(op.f("ix_payments_stan"), "payments", ["stan"], unique=False)
    op.create_table(
        "cases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "new",
                "linking",
                "awaiting_link_review",
                "unlinked",
                "investigating",
                "drafting",
                "awaiting_approval",
                "awaiting_senior_approval",
                "executing",
                "manual_handling",
                "resolved",
                "closed",
                name="case_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            server_default="new",
            nullable=False,
        ),
        sa.Column(
            "sla_category",
            sa.Enum(
                "category_a",
                "category_b",
                "major",
                name="sla_category",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            comment="When the first complaint was received; starts the SLA clock.",
        ),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.Column("link_score", sa.Numeric(precision=3, scale=2), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(link_score IS NULL) OR (payment_id IS NOT NULL)",
            name=op.f("ck_cases_link_score_needs_payment"),
        ),
        sa.CheckConstraint("link_score BETWEEN 0 AND 1", name=op.f("ck_cases_link_score_range")),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"], name=op.f("fk_cases_payment_id_payments")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cases")),
        sa.UniqueConstraint("number", name=op.f("uq_cases_number")),
    )
    op.create_index(op.f("ix_cases_deadline_at"), "cases", ["deadline_at"], unique=False)
    op.create_index(op.f("ix_cases_payment_id"), "cases", ["payment_id"], unique=False)
    op.create_index(op.f("ix_cases_status"), "cases", ["status"], unique=False)
    op.create_table(
        "events",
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
        sa.Column("source_event_id", sa.String(length=128), nullable=False),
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
        sa.Column(
            "event_type",
            sa.Enum(
                "initiated",
                "debited",
                "forwarded",
                "credited",
                "failed",
                "timed_out",
                "reversed",
                name="event_type",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(precision=15, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="PKR", nullable=False),
        sa.Column("sender_account", sa.String(length=34), nullable=False),
        sa.Column("sender_institution", sa.String(length=32), nullable=False),
        sa.Column("beneficiary_account", sa.String(length=34), nullable=True),
        sa.Column("beneficiary_institution", sa.String(length=32), nullable=True),
        sa.Column("rrn", sa.String(length=12), nullable=True),
        sa.Column("stan", sa.String(length=6), nullable=True),
        sa.Column("end_to_end_id", sa.String(length=35), nullable=True),
        sa.Column("response_code", sa.String(length=8), nullable=True),
        sa.Column("raw_payload", sa.Text(), nullable=False),
        sa.Column("raw_payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "raw_payload_sha256 = encode(sha256(convert_to(raw_payload, 'UTF8')), 'hex')",
            name=op.f("ck_events_raw_payload_sha256_matches"),
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_events_amount_positive")),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"], name=op.f("fk_events_payment_id_payments")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
        sa.UniqueConstraint(
            "source_system", "source_event_id", name=op.f("uq_events_source_system_source_event_id")
        ),
    )
    op.create_index(op.f("ix_events_occurred_at"), "events", ["occurred_at"], unique=False)
    op.create_index(
        op.f("ix_events_payment_id_occurred_at"),
        "events",
        ["payment_id", "occurred_at"],
        unique=False,
    )
    op.create_index(op.f("ix_events_rrn"), "events", ["rrn"], unique=False)
    op.create_index(
        op.f("ix_events_sender_account_occurred_at"),
        "events",
        ["sender_account", "occurred_at"],
        unique=False,
    )
    op.create_index(op.f("ix_events_stan"), "events", ["stan"], unique=False)
    op.create_table(
        "audit_log",
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(length=128), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=True),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("prev_hash", sa.String(length=64), nullable=False),
        sa.Column("hash", sa.String(length=64), nullable=False),
        sa.CheckConstraint("hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_audit_log_hash_hex")),
        sa.CheckConstraint("prev_hash ~ '^[0-9a-f]{64}$'", name=op.f("ck_audit_log_prev_hash_hex")),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_audit_log_case_id_cases")),
        sa.PrimaryKeyConstraint("seq", name=op.f("pk_audit_log")),
        sa.UniqueConstraint("hash", name=op.f("uq_audit_log_hash")),
        sa.UniqueConstraint("prev_hash", name=op.f("uq_audit_log_prev_hash")),
    )
    op.create_index(op.f("ix_audit_log_case_id_seq"), "audit_log", ["case_id", "seq"], unique=False)
    op.create_table(
        "complaints",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=128), nullable=True),
        sa.Column("customer_reference", sa.String(length=64), nullable=False),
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
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "sla_category",
            sa.Enum(
                "category_a",
                "category_b",
                "major",
                name="sla_category",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=15, scale=2), nullable=True),
        sa.Column("transaction_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sender_account", sa.String(length=34), nullable=True),
        sa.Column("beneficiary_account", sa.String(length=34), nullable=True),
        sa.Column("counterparty_institution", sa.String(length=32), nullable=True),
        sa.Column("reference", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_complaints_amount_positive")),
        sa.ForeignKeyConstraint(
            ["case_id"], ["cases.id"], name=op.f("fk_complaints_case_id_cases")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_complaints")),
        sa.UniqueConstraint("external_id", name=op.f("uq_complaints_external_id")),
    )
    op.create_index(op.f("ix_complaints_case_id"), "complaints", ["case_id"], unique=False)
    op.create_index(
        op.f("ix_complaints_customer_reference_received_at"),
        "complaints",
        ["customer_reference", "received_at"],
        unique=False,
    )
    _create_protection_triggers()


def downgrade() -> None:
    _drop_protection_triggers()
    op.drop_index(op.f("ix_complaints_customer_reference_received_at"), table_name="complaints")
    op.drop_index(op.f("ix_complaints_case_id"), table_name="complaints")
    op.drop_table("complaints")
    op.drop_index(op.f("ix_audit_log_case_id_seq"), table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index(op.f("ix_events_stan"), table_name="events")
    op.drop_index(op.f("ix_events_sender_account_occurred_at"), table_name="events")
    op.drop_index(op.f("ix_events_rrn"), table_name="events")
    op.drop_index(op.f("ix_events_payment_id_occurred_at"), table_name="events")
    op.drop_index(op.f("ix_events_occurred_at"), table_name="events")
    op.drop_table("events")
    op.drop_index(op.f("ix_cases_status"), table_name="cases")
    op.drop_index(op.f("ix_cases_payment_id"), table_name="cases")
    op.drop_index(op.f("ix_cases_deadline_at"), table_name="cases")
    op.drop_table("cases")
    op.drop_index(op.f("ix_payments_stan"), table_name="payments")
    op.drop_index(op.f("ix_payments_sender_account_first_event_at"), table_name="payments")
    op.drop_index(op.f("ix_payments_rrn"), table_name="payments")
    op.drop_index(
        "ix_payments_open_first_event_at",
        table_name="payments",
        postgresql_where=sa.text("state IN ('sent', 'in_transit')"),
    )
    op.drop_table("payments")
