"""Therapists see every screening of the clinic (decision 10 Dec 2026, L-PSY-SCOPE).

Whoever holds "See screening answers" (screening.view / screening.refer) sees
all screenings of the clinic's patients, whoever sent the link. The tool switch
and the staff access screen now write "all" for a therapist (they wrote "own").
This DATA migration brings the therapists who already have stored rows to the
same place:

- therapist memberships only, active users only,
- screening.view and screening.refer rows that say "own" become "all",
- a "none" row stays (an admin switched it off on purpose), an "all" row stays,
- admin and front desk rows are never touched,
- no row is inserted: a therapist with no row follows the tool switch and the
  resolver as before.

Idempotent: once a row says "all" it is not selected again, so a second run
changes nothing. The count is logged.

DOWNGRADE: the rows are left in place. They are ordinary rows that say what the
app shows, and nothing records which of them this migration changed. To limit a
therapist again, set "See screening answers" to the old scope in Settings >
User Management.

Revision ID: psyscope20261210
Revises: patientform20261208
"""
import logging

import sqlalchemy as sa
from alembic import op

revision = "psyscope20261210"
down_revision = "patientform20261208"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    bind = op.get_bind()
    changed = bind.execute(
        sa.text(
            """
            UPDATE user_permissions up
            SET scope = 'all', updated_at = now()
            FROM memberships m
            JOIN users u ON u.id = m.user_id
            WHERE m.clinic_id = up.clinic_id
              AND m.user_id = up.user_id
              AND m.role = 'therapist'
              AND u.is_active IS TRUE
              AND up.capability_key IN ('screening.view', 'screening.refer')
              AND up.scope = 'own'
            """
        )
    ).rowcount
    log.info("therapist screening scope: %d rows own->all", changed)


def downgrade() -> None:
    log.warning(
        "therapist screening scope downgrade: the screening.view and screening.refer rows of therapists are left "
        "in place (nothing records which ones this migration changed). Set 'See screening answers' per therapist "
        "in Settings > User Management if needed."
    )
