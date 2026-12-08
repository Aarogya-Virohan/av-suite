"""One patient form (L-INTAKE, 8 Dec 2026).

appointment_requests gets the same details the staff "Add Patient" form takes,
the patient's language and the time they agreed to the clinic using them. The
old single `name` is split: the first word is first_name, the rest last_name (a
single word leaves last_name empty). `name` itself is kept.

patients gets preferred_language. request_documents holds the files a patient
added, until the front desk accepts or declines the request.

Every new column is nullable, so the previous code keeps working on this schema.

DOWNGRADE drops the new columns and the table. What patients typed into the new
fields is lost, and files still waiting in storage lose their rows: accept or
decline open requests first, or take a pg_dump.

Revision ID: patientform20261208
Revises: psyadm20261209
"""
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
)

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
    op.drop_index("ix_request_documents_request_id", table_name="request_documents")
    op.drop_table("request_documents")
    op.drop_column("patients", "preferred_language")
    for name, _ in reversed(NEW_REQUEST_COLUMNS):
        op.drop_column("appointment_requests", name)
