"""Tool prices and cart plans: checkout from a list of tools (23 Dec 2026)

Revision ID: toolprice20261223
Revises: mktstore20261223
Create Date: 2026-12-23

Prices belong to tools. The plan of a combination is created when a valid
checkout needs it, and is marked origin = 'cart'. No price is added here.

Upgrade:

- creates subscription_tool_prices (row level security on, without a policy),
- adds subscription_plans.origin; every existing plan is 'hand_loaded'. Plans
  left behind by an earlier downgrade are recognised by their slug and marked
  'cart' again (still switched off; the next checkout that needs one switches
  it on),
- adds checkout_sessions.price_breakdown (empty for existing checkouts).

Downgrade first switches cart plans off, so that older code cannot list or sell
them. No plan, checkout or money record is deleted; the tool prices and the
price breakdowns are.

Roll back by name: `alembic downgrade mktstore20261223`.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "toolprice20261223"
down_revision: Union[str, Sequence[str], None] = "mktstore20261223"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "subscription_tool_prices"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", pg.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("tool_key", sa.String(length=64), nullable=False),
        sa.Column("billing_period", sa.String(length=10), nullable=False),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("gst_rate", sa.Numeric(5, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="INR", nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_tool_prices"),
        sa.UniqueConstraint(
            "tool_key", "billing_period", "version", name="uq_subscription_tool_prices_version"
        ),
        sa.CheckConstraint(
            "billing_period IN ('monthly', 'yearly')",
            name="ck_subscription_tool_prices_billing_period",
        ),
        sa.CheckConstraint(
            "price_paise > 0 AND price_paise % 100 = 0",
            name="ck_subscription_tool_prices_whole_rupees",
        ),
        sa.CheckConstraint(
            "gst_rate BETWEEN 0 AND 100", name="ck_subscription_tool_prices_gst_rate_range"
        ),
        sa.CheckConstraint("version >= 1", name="ck_subscription_tool_prices_version_min"),
    )
    op.create_index(
        "uq_subscription_tool_prices_one_active",
        TABLE,
        ["tool_key", "billing_period"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")

    op.add_column(
        "subscription_plans",
        sa.Column("origin", sa.String(length=16), server_default="hand_loaded", nullable=False),
    )
    # The exact slug of cart.plan_slug(), so a hand-written slug is never caught.
    op.execute(
        "UPDATE subscription_plans SET origin = 'cart' WHERE slug ~ '^cart-[0-9a-f]{40}$'"
    )
    op.create_check_constraint(
        "ck_subscription_plans_origin", "subscription_plans", "origin IN ('hand_loaded', 'cart')"
    )
    op.add_column("checkout_sessions", sa.Column("price_breakdown", pg.JSONB(), nullable=True))


def downgrade() -> None:
    # First: older code sells every active plan it finds.
    op.execute("UPDATE subscription_plans SET is_active = false WHERE origin = 'cart'")
    op.drop_column("checkout_sessions", "price_breakdown")
    op.drop_constraint("ck_subscription_plans_origin", "subscription_plans", type_="check")
    op.drop_column("subscription_plans", "origin")
    op.drop_table(TABLE)
