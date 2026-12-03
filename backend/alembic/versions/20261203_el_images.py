"""EL images (EL-5 / EL-7, 3 Dec 2026): male / female library pictures, 5
"(supported)" jumps hidden, 5 "(seated)" variants renamed to what they show.

exercise_images: one row per exercise and gender, holding the path of the file
in the public bucket "exercise-library". The files are uploaded and the rows
written by scripts/import_exercise_images.py; this revision writes no rows.

Data (global rows only, ids are md5('AV-EX-xxxx')::uuid from f4a9c2e7b1d3, so
they are the same on every database):
- 48 exercises are on the removal list; 43 are already HIDDEN since
  f3b9d1e5a7c4, the other 5 are hidden here. Rows are never deleted.
- 5 visible "(seated)" variants get the name of the exercise their picture
  shows, with a matching description.

Every change is guarded by id and current title: a row that was renamed or
edited by hand is left alone, and the counts are written to the log.
Downgrade puts back exactly these rows and drops the table.

Revision ID: elimg20261203
Revises: cred20261201
"""
import logging

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "elimg20261203"
down_revision = "cred20261201"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")

HIDE: list[tuple[str, str]] = [
    ("a2569690-4f8f-f5da-c8d5-4dbd39c6da07", "Forward hop (supported)"),
    ("94485bf6-5f08-f31d-6712-386abb41fbe4", "Broad jump (supported)"),
    ("0af49e53-a8ca-0814-3c7a-9c9e0952844b", "Box jump (supported)"),
    ("40659046-d5af-12a6-42f6-ed752f4afe7d", "Single-leg box jump (supported)"),
    ("2169b59c-aeaf-8563-b3e9-b96f6562b2c3", "Crossover hop (supported)"),
]

# (id, old title, new title, old description, new description)
RENAME: list[tuple[str, str, str, str, str]] = [
    (
        "fb6f654c-723b-2609-2164-d66c7de0ed13",
        "Standing lumbar extension (seated)",
        "Seated lumbar extension",
        "Sit tall on the front of a chair, hands on your lower back. Gently arch backward through your lower back, then return upright.",
        "Sit tall on a firm stool, arms crossed over your chest. Gently arch your lower back and lift your chest, then slowly return upright.",
    ),
    (
        "14c4e398-ff7a-92dd-03e1-0b7d93d6dfaa",
        "Standing lumbar side bend (seated)",
        "Seated lumbar side bend",
        "Sit tall on a chair, arms by your sides. Reach one hand towards the floor beside the chair to bend sideways, then return. Keep both hips on the seat.",
        "Sit tall on a stool, arms relaxed by your sides. Slowly bend sideways, reaching one hand towards the floor, then return. Keep both hips on the seat.",
    ),
    (
        "598a97a9-6568-e152-e10a-62ce3412e8a4",
        "Hip abduction band standing (seated)",
        "Seated hip abduction with band",
        "Sit on a chair with a band around your knees. Push your knees apart against the band, then return slowly. Keep your feet flat.",
        "Sit tall on a stool with a band looped just above your knees. Push your knees apart against the band, then slowly bring them back together.",
    ),
    (
        "048d94b7-e540-b5da-b4d6-6a2b9ee03478",
        "Hip flexion band standing (seated)",
        "Seated hip flexion march with band",
        "Sit on a chair with a band around your foot and anchored under the other. Lift the knee up against the band, then lower slowly.",
        "Sit tall on a stool, holding the seat, with a band looped around both feet. Lift one knee against the band, then lower slowly.",
    ),
    (
        "883296e9-0ae0-c37e-895f-b444af39ba3a",
        "Hip adduction band standing (seated)",
        "Seated hip adduction (ball/pillow squeeze)",
        "Sit on a chair with a band looped around your knees from the side. Pull the knees together against the band, then return slowly.",
        "Sit tall on a chair with a soft ball or pillow between your knees. Squeeze your knees together, hold briefly, then relax. Keep breathing.",
    ),
]

_MODE = (
    "UPDATE exercises SET rx_mode = :new, updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND clinic_id IS NULL AND title = :title AND rx_mode = :old"
)
# The description changes only while it still holds the text it is replacing.
_RENAME = (
    "UPDATE exercises SET title = :to_t, "
    "description = CASE WHEN description = :from_d THEN :to_d ELSE description END, "
    "updated_at = now() "
    "WHERE id = CAST(:id AS uuid) AND clinic_id IS NULL AND title = :from_t"
)


def upgrade() -> None:
    op.create_table(
        "exercise_images",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column(
            "exercise_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("exercises.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("gender", sa.String(6), nullable=False),
        sa.Column("storage_path", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("exercise_id", "gender", name="uq_exercise_images_exercise_gender"),
        sa.CheckConstraint("gender IN ('male', 'female')", name="ck_exercise_images_gender"),
    )

    bind = op.get_bind()
    hidden = sum(
        bind.execute(sa.text(_MODE), {"id": i, "title": t, "old": "PATIENT", "new": "HIDDEN"}).rowcount
        for i, t in HIDE
    )
    renamed = sum(
        bind.execute(
            sa.text(_RENAME), {"id": i, "from_t": old, "to_t": new, "from_d": od, "to_d": nd}
        ).rowcount
        for i, old, new, od, nd in RENAME
    )
    log.info("elimg20261203: hidden %d of %d, renamed %d of %d", hidden, len(HIDE), renamed, len(RENAME))


def downgrade() -> None:
    bind = op.get_bind()
    for i, old, new, od, nd in RENAME:
        bind.execute(sa.text(_RENAME), {"id": i, "from_t": new, "to_t": old, "from_d": nd, "to_d": od})
    for i, t in HIDE:
        bind.execute(sa.text(_MODE), {"id": i, "title": t, "old": "HIDDEN", "new": "PATIENT"})
    op.drop_table("exercise_images")
