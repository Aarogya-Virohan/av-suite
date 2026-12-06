"""users.name_prefix: optional title (Dr., Mr., Ms., Mrs.) shown before a name

Revision ID: nameprefix20261206
Revises: psylink20261206
Create Date: 2026-12-06

Nullable column, no backfill. Existing accounts keep showing their name as is.
"""

from alembic import op
import sqlalchemy as sa

revision = "nameprefix20261206"
down_revision = "psylink20261206"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("name_prefix", sa.String(length=10), nullable=True))
    op.create_check_constraint(
        "ck_users_name_prefix", "users", "name_prefix IN ('Dr.', 'Mr.', 'Ms.', 'Mrs.')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_users_name_prefix", "users", type_="check")
    op.drop_column("users", "name_prefix")
