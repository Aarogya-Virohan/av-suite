"""One patient form (L-INTAKE, 8 Dec 2026).

appointment_requests gets the same details the staff "Add Patient" form takes,
the patient's language and the time they agreed to the clinic using them. The
old single `name` is split: the first word is first_name, the rest last_name (a
single word leaves last_name empty). `name` itself is kept.

appointment_requests also gets preferred_time (TIME): the exact time the
patient picks on the clock, in place of the fixed slot list. The old
preferred_slot text is converted when it can be read ("10:00 AM", "6:15pm",
"13:45") and left empty when it cannot ("morning"). The preferred_slot column
itself stays, untouched and no longer written, so nothing a patient once chose is
lost and the previous code still runs on this schema; a later clean-up can drop it.

patients gets preferred_language. request_documents holds the files a patient
added, until the front desk accepts or declines the request.

Every new column is nullable, so the previous code keeps working on this schema.

DOWNGRADE drops the new columns and the table, after writing a time picked since
the upgrade back into preferred_slot as "04:25 PM" text. What patients typed into the new
fields is lost, and files still waiting in storage lose their rows: accept or
decline open requests first, or take a pg_dump.

Revision ID: patientform20261208
Revises: psyadm20261209
"""
import re
from datetime import time

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "patientform20261208"
down_revision = "psyadm20261209"
branch_labels = None
depends_on = None

NEW_REQUEST_COLUMNS = (
    ("first_name", sa.String(255)),
    ("last_name", sa.String(255)),
    ("date_of_birth", sa.Date()),
    ("referral_source", sa.String(255)),
    ("preferred_language", sa.String(10)),
    ("consent_at", sa.DateTime(timezone=True)),
    ("preferred_time", sa.Time()),
)

_AM_PM = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\.?$", re.IGNORECASE)
_TWENTY_FOUR = re.compile(r"^(\d{1,2}):(\d{2})$")


def slot_to_time(text: str | None) -> time | None:
    """The time a slot text names, or None when it does not clearly name one."""

    value = (text or "").strip()
    match = _AM_PM.match(value)
    if match:
        hour, minute, half = int(match.group(1)), int(match.group(2) or 0), match.group(3).lower()
        if not (1 <= hour <= 12 and minute <= 59):
            return None
        hour = hour % 12 + (12 if half == "p" else 0)
        return time(hour, minute)
    match = _TWENTY_FOUR.match(value)
    if match and int(match.group(1)) <= 23 and int(match.group(2)) <= 59:
        return time(int(match.group(1)), int(match.group(2)))
    return None

# updated_at is not touched, so no old request looks edited.
SPLIT_NAME = """
UPDATE appointment_requests AS r
SET first_name = split_part(c.full_name, ' ', 1),
    last_name = CASE WHEN strpos(c.full_name, ' ') > 0
                     THEN substr(c.full_name, strpos(c.full_name, ' ') + 1)
                     ELSE '' END
FROM (
    SELECT id, btrim(regexp_replace(name, '\\s+', ' ', 'g')) AS full_name
    FROM appointment_requests
) AS c
WHERE r.id = c.id
"""


def upgrade() -> None:
    for name, kind in NEW_REQUEST_COLUMNS:
        op.add_column("appointment_requests", sa.Column(name, kind, nullable=True))
    op.execute(sa.text(SPLIT_NAME))
    bind = op.get_bind()
    for row in bind.execute(sa.text("SELECT id, preferred_slot FROM appointment_requests WHERE preferred_slot IS NOT NULL")):
        converted = slot_to_time(row.preferred_slot)
        if converted:
            bind.execute(
                sa.text("UPDATE appointment_requests SET preferred_time = :t WHERE id = :id"),
                {"t": converted, "id": row.id},
            )
    op.add_column("patients", sa.Column("preferred_language", sa.String(10), nullable=True))
    op.create_table(
        "request_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("clinic_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("appointment_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("category", postgresql.ENUM(name="document_category", create_type=False), nullable=False),
        sa.Column("storage_key", sa.String(1024), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("file_type", sa.String(100), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_request_documents_request_id", "request_documents", ["request_id"])


def downgrade() -> None:
    # A time picked after the upgrade becomes the old text; an old slot stays as it was.
    op.execute(
        sa.text(
            "UPDATE appointment_requests SET preferred_slot = to_char(preferred_time, 'HH12:MI AM') "
            "WHERE preferred_time IS NOT NULL AND preferred_slot IS NULL"
        )
    )
    op.drop_index("ix_request_documents_request_id", table_name="request_documents")
    op.drop_table("request_documents")
    op.drop_column("patients", "preferred_language")
    for name, _ in reversed(NEW_REQUEST_COLUMNS):
        op.drop_column("appointment_requests", name)
