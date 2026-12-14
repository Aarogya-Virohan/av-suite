"""EL: hide two wrong "(supported)" rows (14 Dec 2026)

Revision ID: elhide20261214
Revises: eltags20261210
Create Date: 2026-12-14

Decision Onkar 10 Dec: these two global rows of the AV master list are not
needed and are not listed in the Exercise Library:

- AV-EX-0671 "Quadruped scapular protraction (supported)" (the same exercise
  as AV-EX-0093)
- AV-EX-0672 "Quadruped scapular retraction (supported)"

Upgrade sets rx_mode to HIDDEN (row kept, not listed, searched or prescribed),
the same way revision f3b9d1e5a7c4 did for the "(seated)" copies. Ids are
md5('AV-EX-xxxx')::uuid. Only global rows (clinic_id IS NULL) that are still
PATIENT change. AV-EX-0777, 0858 and 1244 are not touched.

If a prescription or a template already uses one of the two rows, upgrade
stops with an error and changes nothing.

Downgrade puts HIDDEN back to PATIENT for the same two rows.
Roll back by name: `alembic downgrade eltags20261210`.
"""

from __future__ import annotations

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "elhide20261214"
down_revision: Union[str, Sequence[str], None] = "eltags20261210"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

HIDE_KEYS: tuple[str, ...] = ("AV-EX-0671", "AV-EX-0672")

_IDS = "SELECT md5(v)::uuid FROM jsonb_array_elements_text(CAST(:keys AS jsonb)) AS t(v)"


def _set_mode(new: str, old: str) -> None:
    op.get_bind().execute(
        sa.text(
            "UPDATE exercises SET rx_mode = :new, updated_at = now() "
            f"WHERE id IN ({_IDS}) AND clinic_id IS NULL AND rx_mode = :old"
        ),
        {"keys": json.dumps(list(HIDE_KEYS)), "new": new, "old": old},
    )


def _in_use() -> list[str]:
    rows = op.get_bind().execute(
        sa.text(
            "SELECT 'prescription_items' AS src, count(*) AS n FROM prescription_items "
            f"WHERE exercise_id IN ({_IDS}) "
            "UNION ALL SELECT 'exercise_template_items', count(*) FROM exercise_template_items "
            f"WHERE exercise_id IN ({_IDS})"
        ),
        {"keys": json.dumps(list(HIDE_KEYS))},
    ).all()
    return [f"{src}: {n}" for src, n in rows if n]


def upgrade() -> None:
    used = _in_use()
    if used:
        raise RuntimeError(
            "elhide20261214 stopped: AV-EX-0671 / AV-EX-0672 are used by " + ", ".join(used)
            + ". Nothing was changed."
        )
    _set_mode("HIDDEN", "PATIENT")


def downgrade() -> None:
    _set_mode("PATIENT", "HIDDEN")
