"""Translated exercise texts for the prescription PDF (25 Dec 2026, EL-D-023)

Revision ID: exttr20261225
Revises: elfix20261224
Create Date: 2026-12-25

Creates exercise_translations (row level security on, without a policy). The
table starts empty: translations are loaded later with
app/scripts/load_exercise_translations.py. No existing row is changed.

Downgrade drops the table with every loaded translation; the files they were
loaded from bring them back.

Roll back by name: `alembic downgrade elfix20261224`.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "exttr20261225"
down_revision: Union[str, Sequence[str], None] = "elfix20261224"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "exercise_translations"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("exercise_id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("lang", sa.String(length=8), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_exercise_translations"),
        sa.ForeignKeyConstraint(
            ["exercise_id"], ["exercises.id"], name="fk_exercise_translations_exercise_id", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("exercise_id", "lang", name="uq_exercise_translations_exercise_lang"),
    )
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table(TABLE)
