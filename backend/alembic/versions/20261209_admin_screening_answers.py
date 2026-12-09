"""Admins see screening answers by default (decision 9 Dec 2026).

Since #105 an admin did not hold "See screening answers" unless another admin
switched it on, so an admin (Shivank sir) opening a screened patient saw no
Psychosocial report. The default is now on for admins (scope all). New admins
follow the role template in the app. This DATA migration gives the same to the
admins who already exist:

- active admin memberships only,
- only in clinics where Psychosocial Screening is in the plan (enabled
  workspace product) and the admin's own tool switch (screening.assign) is not
  switched off,
- screening.view and screening.refer are set to "all" (an "own" or "none" row
  from before is replaced),
- therapists and front desk are never touched.

Idempotent: a row that already says "all" is left alone, so a second run
grants nothing. The counts are logged.

DOWNGRADE: the rows are left in place. They are ordinary admin rows that say
what the app shows, and nothing records which of them this migration wrote.
To take the access away from one admin, switch "See screening answers" off in
Settings > User Management.

Revision ID: psyadm20261209
Revises: elreg20261209
"""
import logging
import uuid

import sqlalchemy as sa
from alembic import op

revision = "psyadm20261209"
down_revision = "elreg20261209"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")

KEYS = ("screening.view", "screening.refer")


def upgrade() -> None:
    bind = op.get_bind()
    admins = bind.execute(
        sa.text(
            """
            SELECT m.clinic_id, m.user_id
            FROM memberships m
            JOIN users u ON u.id = m.user_id
            WHERE m.role = 'admin'
              AND u.is_active IS TRUE
              AND EXISTS (
                SELECT 1 FROM workspace_products wp
                WHERE wp.clinic_id = m.clinic_id
                  AND wp.product_id = 'psycho-social-screening'
                  AND wp.status = 'enabled'
              )
              AND NOT EXISTS (
                SELECT 1 FROM user_permissions up
                WHERE up.clinic_id = m.clinic_id
                  AND up.user_id = m.user_id
                  AND up.capability_key = 'screening.assign'
                  AND up.scope = 'none'
              )
            """
        )
    ).all()

    granted = rows_written = 0
    for clinic_id, user_id in admins:
        changed = False
        for key in KEYS:
            current = bind.execute(
                sa.text(
                    "SELECT id, scope::text FROM user_permissions "
                    "WHERE clinic_id = :c AND user_id = :u AND capability_key = :k"
                ),
                {"c": clinic_id, "u": user_id, "k": key},
            ).first()
            if current is None:
                bind.execute(
                    sa.text(
                        "INSERT INTO user_permissions (id, clinic_id, user_id, capability_key, scope) "
                        "VALUES (:id, :c, :u, :k, 'all')"
                    ),
                    {"id": uuid.uuid4(), "c": clinic_id, "u": user_id, "k": key},
                )
            elif current[1] != "all":
                bind.execute(
                    sa.text("UPDATE user_permissions SET scope = 'all', updated_at = now() WHERE id = :id"),
                    {"id": current[0]},
                )
            else:
                continue
            changed = True
            rows_written += 1
        granted += int(changed)
    log.info(
        "admin screening answers: %d admins granted, %d rows written, %d active admins in clinics with Psychosocial on",
        granted, rows_written, len(admins),
    )


def downgrade() -> None:
    log.warning(
        "admin screening answers downgrade: the screening.view and screening.refer rows of admins are left in place "
        "(nothing records which ones this migration wrote). Switch 'See screening answers' off per admin in "
        "Settings > User Management if needed."
    )
