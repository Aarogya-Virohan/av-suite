"""Credentials (D-045 / D-047, 1 Dec 2026): forced password change, session
versions, case-insensitive unique clinic codes.

users.must_change_password (bool, default false): every existing user gets
false, so no current clinic is locked out by this release.
users.token_version (int, default 0): access tokens carry it; a password
change or reset raises it and every older token stops working. Old tokens
without the claim count as version 0, so nobody is signed out by the deploy.
clinics: unique index on lower(code). The older case-sensitive constraint
uq_clinics_code stays.

Before the index is built the migration looks for clinics whose codes are the
same apart from letter case. If there are any it stops with a message that
lists them and changes nothing; it never renames a code. Fix the clinics by
hand (Control Center code change is only for the future, or SQL by Onkar) and
run it again.

Downgrade drops the index and both columns.

Revision ID: cred20261201
Revises: brnum20261127
"""
import sqlalchemy as sa
from alembic import op

revision = "cred20261201"
down_revision = "brnum20261127"
branch_labels = None
depends_on = None

INDEX = "uq_clinics_code_lower"


def _refuse_duplicate_codes() -> None:
    rows = op.get_bind().execute(
        sa.text(
            """
            SELECT lower(code) AS folded,
                   string_agg(code || ' (' || name || ', ' || id::text || ')', '; ' ORDER BY created_at, id) AS clinics
            FROM clinics
            GROUP BY lower(code)
            HAVING count(*) > 1
            ORDER BY lower(code)
            """
        )
    ).fetchall()
    if not rows:
        return
    listing = "\n".join(f"  {r.folded.upper()}: {r.clinics}" for r in rows)
    raise RuntimeError(
        "Migration cred20261201 stopped: these clinic codes are used by more than "
        "one clinic when letter case is ignored, so the unique index on "
        "lower(clinics.code) cannot be created. Nothing was changed or renamed.\n"
        f"{listing}\n"
        "Give all but one of each group a different code, then run the migration again."
    )


def upgrade() -> None:
    _refuse_duplicate_codes()
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(INDEX, "clinics", [sa.text("lower(code)")], unique=True)


def downgrade() -> None:
    op.drop_index(INDEX, table_name="clinics")
    op.drop_column("users", "token_version")
    op.drop_column("users", "must_change_password")
