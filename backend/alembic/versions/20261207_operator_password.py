"""Operator password (L-OPW, 7 Dec 2026): forced first password change for
Control Center operators made with the CLI.

platform_operators.must_change_password (bool, default false). Every operator
that exists today gets false, so nobody is asked to change anything by this
release. The create command sets it to true for new operators.

Downgrade drops the column.

Revision ID: opw20261207
Revises: nameprefix20261206
"""
import sqlalchemy as sa
from alembic import op

revision = "opw20261207"
down_revision = "nameprefix20261206"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "platform_operators",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("platform_operators", "must_change_password")
