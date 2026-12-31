"""Keys of finished saves, so that a repeated save is not stored twice (30 Dec 2026, BT-B5)

Revision ID: saveonce20261230
Revises: exttr20261225
Create Date: 2026-12-30

Creates save_once_keys (row level security on, without a policy). The table
starts empty, rows live for a day. No existing table or row is changed.

Downgrade drops the table: only the protection against repeated saves is lost.

Roll back by name: `alembic downgrade exttr20261225`.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "saveonce20261230"
down_revision: Union[str, Sequence[str], None] = "exttr20261225"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "save_once_keys"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("clinic_id", pg.UUID(as_uuid=True), nullable=True),
        sa.Column("attempt", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("body_hash", sa.String(length=64), nullable=True),
        sa.Column("status", sa.SmallInteger(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_save_once_keys"),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"], name="fk_save_once_keys_clinic_id", ondelete="CASCADE"),
    )
    op.create_index("ix_save_once_keys_clinic_id", TABLE, ["clinic_id"])
    op.create_index("ix_save_once_keys_created_at", TABLE, ["created_at"])
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table(TABLE)
