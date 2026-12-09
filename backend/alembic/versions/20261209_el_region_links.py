"""Link library exercises to their Joint/Region value (EL filter counts, 9 Dec 2026).

The filter panel counts and filters from exercise_category_links. Exercises
imported from the bank carry a domain and a category link, but no Joint/Region
link, so values such as Cervical showed 0 and a click returned nothing, while
the exercise's body_part text said "Neck".

This revision writes the missing Joint/Region links from body_part:
- only exercises that have NO Joint/Region link yet are looked at, so a link a
  therapist or an earlier migration set is never changed;
- body_part is read trimmed and case-insensitive, with the mapping below;
- a body_part that is not a joint or region (Neuro, Sports, Balance & Gait,
  Cardiopulmonary and so on) is left alone and counted in the log;
- nothing is deleted and nothing is updated, rows are only added; running it
  twice adds nothing the second time.

The mapping and the namespace are copied here on purpose, so a later change in
app/services can never change what this revision does. A test checks that
every target exists in the category list.

DOWNGRADE: the added links look the same as links set by hand, so downgrade
removes nothing. The extra links are harmless (they only make the panel count
what the filter returns).
"""

import json
import logging
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "elreg20261209"
down_revision: Union[str, Sequence[str], None] = "phone20261207"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

log = logging.getLogger("alembic.runtime.migration")

REGION_NAMESPACE = uuid.UUID("6f1c2b8e-4a7d-5e93-9b1f-0c3d5a7e9f21")

# body_part (lower case) -> Joint/Region value names.
BODY_PART_REGIONS: dict[str, tuple[str, ...]] = {
    "neck": ("Cervical",),
    "cervical": ("Cervical",),
    "cervical spine": ("Cervical",),
    "jaw": ("TMJ",),
    "tmj": ("TMJ",),
    "face": ("Facial",),
    "vestibular": ("Vestibular",),
    "shoulder": ("Shoulder",),
    "shoulders": ("Shoulder",),
    "arms": ("Arms",),
    "arm": ("Arms",),
    "elbow": ("Elbow",),
    "wrist": ("Wrist",),
    "hand": ("Hand & fingers",),
    "chest": ("Chest",),
    "upper back": ("Thoracic",),
    "thoracic": ("Thoracic",),
    "spine": ("Back",),
    "lower back": ("Lumbar",),
    "lumbar": ("Lumbar",),
    "pelvis": ("Core & pelvis",),
    "core": ("Core & pelvis",),
    "pelvic floor": ("Pelvic floor",),
    "hip": ("Hips",),
    "hips": ("Hips",),
    "glutes": ("Hips",),
    "legs": ("Legs",),
    "knee": ("Knee",),
    "ankle": ("Ankle",),
    "foot": ("Foot",),
    "ankle & foot": ("Ankle", "Foot"),
    "full body": ("Total body",),
    "whole body": ("Total body",),
}


def _region_id(name: str) -> uuid.UUID:
    return uuid.uuid5(REGION_NAMESPACE, f"joint_region:{name}")


def backfill(bind) -> dict:
    """Add the missing Joint/Region links. Returns what it did, for the log."""
    present = {
        str(row[0]) for row in bind.execute(sa.text("SELECT id FROM exercise_categories WHERE group_key = 'joint_region'"))
    }
    todo = bind.execute(
        sa.text(
            "SELECT e.id, e.body_part FROM exercises e WHERE NOT EXISTS ("
            "SELECT 1 FROM exercise_category_links l JOIN exercise_categories c ON c.id = l.category_id "
            "WHERE l.exercise_id = e.id AND c.group_key = 'joint_region')"
        )
    ).all()
    rows: list[dict] = []
    per_region: dict[str, int] = {}
    unmapped: dict[str, int] = {}
    for exercise_id, body_part in todo:
        key = (body_part or "").strip().lower()
        regions = BODY_PART_REGIONS.get(key)
        if not regions:
            label = (body_part or "").strip() or "(empty)"
            unmapped[label] = unmapped.get(label, 0) + 1
            continue
        for name in regions:
            if str(_region_id(name)) not in present:
                continue
            rows.append({"e": str(exercise_id), "c": str(_region_id(name))})
            per_region[name] = per_region.get(name, 0) + 1
    if rows:
        bind.execute(
            sa.text(
                "INSERT INTO exercise_category_links (exercise_id, category_id) "
                "VALUES (CAST(:e AS uuid), CAST(:c AS uuid)) ON CONFLICT DO NOTHING"
            ) if bind.dialect.name == "postgresql" else sa.text(
                "INSERT OR IGNORE INTO exercise_category_links (exercise_id, category_id) VALUES (:e, :c)"
            ),
            rows,
        )
    result = {"checked": len(todo), "added": len(rows), "per_region": per_region, "unmapped": unmapped}
    log.info("el_region_links: %s", json.dumps(result, sort_keys=True))
    return result


def upgrade() -> None:
    backfill(op.get_bind())


def downgrade() -> None:
    log.info("el_region_links: downgrade removes nothing (added links are indistinguishable from manual ones)")
