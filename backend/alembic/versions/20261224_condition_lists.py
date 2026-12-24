"""Ready lists: conditions with phases of exercises (24 Dec 2026)

Revision ID: condlist20261224
Revises: toolprice20261223
Create Date: 2026-12-24

Roadmap row 3.41. A ready list is one condition (frozen shoulder, for example)
with its phases. Each phase is a row of exercise_templates with condition_id
set, and its exercises are exercise_template_items. No list is added here: they
are loaded later with app/scripts/load_condition_lists.py.

Upgrade creates av_conditions (row level security on, without a policy) and
adds nullable columns to exercise_templates. No existing row is changed.

Downgrade deletes the phases of the ready lists, with their exercises, and then
the new columns and the table. The clinics' own templates and every
prescription stay as they are.

Roll back by name: `alembic downgrade toolprice20261223`.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "condlist20261224"
down_revision: Union[str, Sequence[str], None] = "toolprice20261223"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "av_conditions"
TEMPLATES = "exercise_templates"
TEXT_COLUMNS = ("goals", "start_when", "move_on_when", "precautions")


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("specialty", sa.String(length=80), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("red_flags", sa.Text(), nullable=True),
        sa.Column("sources", pg.JSONB(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_av_conditions"),
        sa.UniqueConstraint("key", name="uq_av_conditions_key"),
        sa.CheckConstraint("version >= 1", name="ck_av_conditions_version_min"),
    )
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")

    op.add_column(TEMPLATES, sa.Column("condition_id", pg.UUID(as_uuid=True), nullable=True))
    op.add_column(TEMPLATES, sa.Column("phase_order", sa.Integer(), nullable=True))
    op.add_column(TEMPLATES, sa.Column("phase_name", sa.String(length=120), nullable=True))
    op.add_column(TEMPLATES, sa.Column("timing", sa.String(length=200), nullable=True))
    for name in TEXT_COLUMNS:
        op.add_column(TEMPLATES, sa.Column(name, sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_exercise_templates_condition_id", TEMPLATES, TABLE, ["condition_id"], ["id"], ondelete="CASCADE"
    )
    op.create_unique_constraint(
        "uq_exercise_templates_condition_phase", TEMPLATES, ["condition_id", "phase_order"]
    )
    # A phase belongs to every clinic, and always has its place and its name.
    op.create_check_constraint(
        "ck_exercise_templates_condition_row",
        TEMPLATES,
        "condition_id IS NULL OR"
        " (clinic_id IS NULL AND phase_order IS NOT NULL AND phase_name IS NOT NULL)",
    )


def downgrade() -> None:
    # Before the columns go: without condition_id a phase would look like a template.
    op.execute(f"DELETE FROM {TEMPLATES} WHERE condition_id IS NOT NULL")
    op.drop_constraint("ck_exercise_templates_condition_row", TEMPLATES, type_="check")
    op.drop_constraint("uq_exercise_templates_condition_phase", TEMPLATES, type_="unique")
    op.drop_constraint("fk_exercise_templates_condition_id", TEMPLATES, type_="foreignkey")
    for name in (*reversed(TEXT_COLUMNS), "timing", "phase_name", "phase_order", "condition_id"):
        op.drop_column(TEMPLATES, name)
    op.drop_table(TABLE)
