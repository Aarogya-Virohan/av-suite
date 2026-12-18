"""Add Aether runtime controls, accounting, conversation identities and leases.

Revision ID: aether20261218
Revises: mfaprep20261216
Create Date: 2026-12-18
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "aether20261218"
down_revision: Union[str, Sequence[str], None] = "mfaprep20261216"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "aether_runtime_control",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "daily_token_budget", sa.Integer(), nullable=False, server_default="100000"
        ),
        sa.Column(
            "global_concurrency_limit", sa.Integer(), nullable=False, server_default="8"
        ),
        sa.Column(
            "active_conversation_limit",
            sa.Integer(),
            nullable=False,
            server_default="5",
        ),
        sa.Column(
            "conversation_idle_seconds",
            sa.Integer(),
            nullable=False,
            server_default="1800",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("platform_operators.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.CheckConstraint("id = 1", name="ck_aether_runtime_control_singleton"),
        sa.CheckConstraint(
            "daily_token_budget > 0 AND global_concurrency_limit > 0 AND active_conversation_limit > 0 AND conversation_idle_seconds > 0",
            name="ck_aether_runtime_control_limits_positive",
        ),
    )
    op.create_table(
        "aether_token_reservations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "clinic_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clinics.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("idempotency_key", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("call_index", sa.Integer(), nullable=False),
        sa.Column("budget_day", sa.Date(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False),
        sa.Column("actual_input_tokens", sa.Integer(), nullable=True),
        sa.Column("actual_output_tokens", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(12), nullable=False, server_default="reserved"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "clinic_id",
            "user_id",
            "idempotency_key",
            "call_index",
            name="uq_aether_reservation_request_call",
        ),
        sa.CheckConstraint(
            "call_index BETWEEN 0 AND 2", name="ck_aether_reservation_call_index"
        ),
        sa.CheckConstraint(
            "(state = 'refused' AND reserved_tokens = 0) OR (state != 'refused' AND reserved_tokens > 0)",
            name="ck_aether_reservation_tokens_positive",
        ),
        sa.CheckConstraint(
            "state IN ('reserved', 'settled', 'released', 'uncertain', 'refused')",
            name="ck_aether_reservation_state",
        ),
        sa.CheckConstraint(
            "actual_input_tokens IS NULL OR actual_input_tokens >= 0",
            name="ck_aether_input_tokens_nonnegative",
        ),
        sa.CheckConstraint(
            "actual_output_tokens IS NULL OR actual_output_tokens >= 0",
            name="ck_aether_output_tokens_nonnegative",
        ),
        sa.CheckConstraint(
            "state != 'settled' OR (actual_input_tokens IS NOT NULL AND actual_output_tokens IS NOT NULL)",
            name="ck_aether_settled_usage_present",
        ),
    )
    op.create_index(
        "ix_aether_reservations_clinic_day_state",
        "aether_token_reservations",
        ["clinic_id", "budget_day", "state"],
    )
    op.create_index(
        "ix_aether_reservations_created_at", "aether_token_reservations", ["created_at"]
    )
    op.create_table(
        "aether_conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "clinic_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clinics.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "last_activity_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("turn_lease_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("turn_lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "clinic_id",
            "user_id",
            "conversation_id",
            name="uq_aether_conversation_identity",
        ),
        sa.CheckConstraint(
            "(turn_lease_id IS NULL) = (turn_lease_expires_at IS NULL)",
            name="ck_aether_conversation_turn_lease_pair",
        ),
    )
    op.create_index(
        "ix_aether_conversations_user_expiry",
        "aether_conversations",
        ["clinic_id", "user_id", "expires_at"],
    )
    op.create_index(
        "ix_aether_conversations_expiry", "aether_conversations", ["expires_at"]
    )
    op.create_table(
        "aether_provider_leases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("request_key", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "acquired_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "expires_at > acquired_at",
            name="ck_aether_provider_lease_positive_lifetime",
        ),
    )
    op.create_index(
        "ix_aether_provider_leases_expiry", "aether_provider_leases", ["expires_at"]
    )
    op.execute(
        sa.text("INSERT INTO aether_runtime_control (id, enabled) VALUES (1, false)")
    )


def downgrade() -> None:
    # Per approved runbook: disable, drain leases and archive accounting first.
    op.drop_index(
        "ix_aether_provider_leases_expiry", table_name="aether_provider_leases"
    )
    op.drop_table("aether_provider_leases")
    op.drop_index("ix_aether_conversations_expiry", table_name="aether_conversations")
    op.drop_index(
        "ix_aether_conversations_user_expiry", table_name="aether_conversations"
    )
    op.drop_table("aether_conversations")
    op.drop_index(
        "ix_aether_reservations_created_at", table_name="aether_token_reservations"
    )
    op.drop_index(
        "ix_aether_reservations_clinic_day_state",
        table_name="aether_token_reservations",
    )
    op.drop_table("aether_token_reservations")
    op.drop_table("aether_runtime_control")
