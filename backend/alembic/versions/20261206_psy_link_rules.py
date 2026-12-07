"""Psychosocial Screening link rules (6 Dec 2026): requests for a new link and
a picked repeat date.

- psychosocial_link_requests: a patient asks for their link to work again
  after the 24 hours; the clinic approves or declines. One pending request per
  link (partial unique index).
- psychosocial_schedules.first_due_on: the date the clinic picked for the next
  screening. NULL for every existing row, which keeps their interval rule.

No existing row is changed: links already sent keep their expires_at.
Downgrade drops the table and the column.

Revision ID: psylink20261206
Revises: elimg20261203
Create Date: 2026-12-06
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID as PGUUID

revision: str = "psylink20261206"
down_revision: Union[str, Sequence[str], None] = "elimg20261203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "psychosocial_link_requests"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column("clinic_id", PGUUID(as_uuid=True), sa.ForeignKey("clinics.id", ondelete="CASCADE"), nullable=False),
        sa.Column("patient_id", PGUUID(as_uuid=True), sa.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "assignment_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("psychosocial_assignments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", PGUUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'declined', 'closed')", name="ck_psy_link_request_status"
        ),
    )
    op.create_index("ix_psy_link_requests_clinic_status", TABLE, ["clinic_id", "status"])
    op.create_index(
        "uq_psy_link_requests_pending",
        TABLE,
        ["assignment_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
        sqlite_where=sa.text("status = 'pending'"),
    )
    op.add_column("psychosocial_schedules", sa.Column("first_due_on", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("psychosocial_schedules", "first_due_on")
    op.drop_index("uq_psy_link_requests_pending", table_name=TABLE)
    op.drop_index("ix_psy_link_requests_clinic_status", table_name=TABLE)
    op.drop_table(TABLE)
