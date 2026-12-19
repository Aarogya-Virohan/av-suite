"""Only the clinic owner sees screening answers by default (S-D-044, 19 Dec 2026).

Until now every admin held screening.view and screening.refer: the admin
template gave them, and psyadm20261209 also wrote rows with scope "all" for the
active admins of clinics with Psychosocial on. The app now leaves them out of the
admin template and gives them to the clinic owner only. The stored rows would
still give them to every other admin, so this DATA migration removes them:

- for every admin membership whose user is NOT the owner of that clinic,
- the owner by the same rule as app/services/clinic_owner.clinic_owner_id: the
  clinic's admin who is org_owner of the clinic's organisation, else its oldest
  admin membership (created_at, then user id),
- the screening.view and screening.refer rows of that clinic with scope "all" or
  "own" are deleted. A "none" row stays. No owner, therapist or front desk row
  and no other key is touched.

Idempotent: a second run finds nothing to delete. The counts are logged.

DOWNGRADE: changes nothing (nothing records which rows were deleted, and the
previous code would show the answers to every admin anyway through the admin
template). To give the access back, the owner switches "See screening answers"
on in Settings > User Management.

Revision ID: owneracc20261220
Revises: mfaprep20261216
"""
import logging

import sqlalchemy as sa
from alembic import op

revision = "owneracc20261220"
down_revision = "mfaprep20261216"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")

# One row per clinic: its owner. Same order as clinic_owner_id().
OWNER_SQL = """
SELECT clinic_id, user_id FROM (
    SELECT m.clinic_id, m.user_id,
           row_number() OVER (
               PARTITION BY m.clinic_id
               ORDER BY (om.role = 'org_owner') DESC NULLS LAST, m.created_at, m.user_id
           ) AS rn
    FROM memberships m
    JOIN clinics c ON c.id = m.clinic_id
    LEFT JOIN organization_memberships om
           ON om.user_id = m.user_id AND om.organization_id = c.organization_id
    WHERE m.role = 'admin'
) ranked
WHERE rn = 1
"""

# Stored answer rows of admins who are not the owner of that clinic.
TARGET_SQL = f"""
SELECT up.id
FROM user_permissions up
JOIN memberships m ON m.clinic_id = up.clinic_id AND m.user_id = up.user_id AND m.role = 'admin'
LEFT JOIN ({OWNER_SQL}) owner ON owner.clinic_id = up.clinic_id AND owner.user_id = up.user_id
WHERE owner.user_id IS NULL
  AND up.capability_key IN ('screening.view', 'screening.refer')
  AND up.scope::text IN ('all', 'own')
"""


def upgrade() -> None:
    bind = op.get_bind()
    counts = bind.execute(
        sa.text(
            f"""
            SELECT count(*) AS rows, count(DISTINCT (up.clinic_id, up.user_id)) AS admins,
                   count(DISTINCT up.clinic_id) AS clinics
            FROM user_permissions up WHERE up.id IN ({TARGET_SQL})
            """
        )
    ).one()
    deleted = bind.execute(sa.text(f"DELETE FROM user_permissions WHERE id IN ({TARGET_SQL})")).rowcount
    log.info(
        "owner screening access: %d rows deleted for %d admins (not the owner) in %d clinics",
        deleted, counts.admins, counts.clinics,
    )


def downgrade() -> None:
    log.warning(
        "owner screening access downgrade: nothing is changed (nothing records which rows were deleted). "
        "The owner can switch 'See screening answers' on per admin in Settings > User Management."
    )
