"""Two-step login and password reset: database foundation (16 Dec 2026)

Revision ID: mfaprep20261216
Revises: paymig20261215
Create Date: 2026-12-16

Lane AUTH-a. Database only: no route, service or screen reads or writes any of
this yet, so nothing changes for any user.

Upgrade:

- users: mfa_secret (Fernet-encrypted text), mfa_enabled (false for every
  existing row), mfa_last_step (last accepted authenticator step), mfa_enabled_at.
  CHECK: two-step cannot be on without a secret.
- clinics: mfa_policy, 'optional' for every existing row
  (optional | admins | everyone).
- user_recovery_codes: one row per recovery code (only a hash is stored).
- password_reset_tokens: one row per reset link (only a hash is stored).
- row level security on for both new tables, without a policy and without FORCE
  (the app role owns the tables, so the app is not affected).

Downgrade drops the two tables and the added columns. Once two-step login is in
use that deletes every enrolled secret and recovery code, so people would have to
enrol again; do not downgrade after AUTH-b is live unless that is wanted.

Roll back by name: `alembic downgrade paymig20261215`.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "mfaprep20261216"
down_revision: Union[str, Sequence[str], None] = "paymig20261215"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES: tuple[str, ...] = ("user_recovery_codes", "password_reset_tokens")


def upgrade() -> None:
    # a. users
    op.add_column("users", sa.Column("mfa_secret", sa.Text(), nullable=True))
    op.add_column(
        "users",
        sa.Column("mfa_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("users", sa.Column("mfa_last_step", sa.Integer(), nullable=True))
    op.add_column("users", sa.Column("mfa_enabled_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_users_mfa_enabled_needs_secret",
        "users",
        "mfa_enabled = false OR mfa_secret IS NOT NULL",
    )

    # b. clinics
    op.add_column(
        "clinics",
        sa.Column("mfa_policy", sa.String(length=10), server_default="optional", nullable=False),
    )
    op.create_check_constraint(
        "ck_clinics_mfa_policy",
        "clinics",
        "mfa_policy IN ('optional', 'admins', 'everyone')",
    )

    # c. new tables
    op.create_table(
        "user_recovery_codes",
        sa.Column("id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_user_recovery_codes"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_user_recovery_codes_user_id", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("user_id", "code_hash", name="uq_user_recovery_codes_user_id_code_hash"),
    )

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_password_reset_tokens"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_password_reset_tokens_user_id", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("token_hash", name="uq_password_reset_tokens_token_hash"),
    )
    op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"])

    # d. Row level security on, no policy, no FORCE.
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)

    op.drop_constraint("ck_clinics_mfa_policy", "clinics", type_="check")
    op.drop_column("clinics", "mfa_policy")

    op.drop_constraint("ck_users_mfa_enabled_needs_secret", "users", type_="check")
    op.drop_column("users", "mfa_enabled_at")
    op.drop_column("users", "mfa_last_step")
    op.drop_column("users", "mfa_enabled")
    op.drop_column("users", "mfa_secret")
