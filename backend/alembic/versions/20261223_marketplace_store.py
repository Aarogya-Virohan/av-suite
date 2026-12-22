"""Public marketplace: store, content and login invite tables (23 Dec 2026)

Revision ID: mktstore20261223
Revises: owneracc20261220
Create Date: 2026-12-23

Roadmap row 1.12. Database foundation for the public marketplace. Nothing
changes for any user: no route, service or screen uses these tables yet and no
row is added.

Upgrade creates 10 tables and their indexes and switches row level security on
for each, without a policy and without FORCE (the app role owns the tables, so
the app is not affected). No existing table is altered.

Downgrade stops, before changing anything, if a paid store order exists (see
_guard). Otherwise it drops the 10 tables, and with them every row in them,
including newsletter sign-ups, content posts and login invites.

Roll back by name: `alembic downgrade owneracc20261220`.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "mktstore20261223"
down_revision: Union[str, Sequence[str], None] = "owneracc20261220"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Parents first. Downgrade drops them in reverse.
TABLES: tuple[str, ...] = (
    "store_tool_pages",
    "store_categories",
    "store_brands",
    "store_products",
    "content_posts",
    "store_site_items",
    "newsletter_signups",
    "store_orders",
    "store_order_items",
    "login_invites",
)


def _id() -> sa.Column:
    return sa.Column("id", pg.UUID(as_uuid=True), nullable=False)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _uuid(name: str, nullable: bool) -> sa.Column:
    return sa.Column(name, pg.UUID(as_uuid=True), nullable=nullable)


def _str(name: str, length: int, nullable: bool = False, default: str | None = None) -> sa.Column:
    return sa.Column(name, sa.String(length=length), server_default=default, nullable=nullable)


def _text(name: str, nullable: bool) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=nullable)


def _json_list(name: str) -> sa.Column:
    return sa.Column(
        name,
        sa.JSON().with_variant(pg.JSONB(), "postgresql"),
        server_default=sa.text("'[]'"),
        nullable=False,
    )


def _bool(name: str, default: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), server_default=sa.text(default), nullable=False)


def _int(name: str, default: str | None = None) -> sa.Column:
    return sa.Column(
        name, sa.Integer(), server_default=None if default is None else sa.text(default), nullable=False
    )


def _money(name: str, nullable: bool = False, default: str | None = None) -> sa.Column:
    return sa.Column(
        name, sa.BigInteger(), server_default=None if default is None else sa.text(default), nullable=nullable
    )


def _time(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _pk(table: str, column: str = "id") -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint(column, name=f"pk_{table}")


def _unique(table: str, column: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint(column, name=f"uq_{table}_{column}")


def upgrade() -> None:
    op.create_table(
        "store_tool_pages",
        _id(),
        *_stamps(),
        _str("slug", 120),
        _str("product_key", 80, nullable=True),
        _str("name", 255),
        _str("tool_group", 20),
        _str("verb", 60, nullable=True),
        _text("summary", nullable=False),
        _json_list("outcomes"),
        _text("image_path", nullable=True),
        _bool("is_dark", "false"),
        _str("state", 20, default="coming_soon"),
        _int("sort_order", "0"),
        _str("seo_title", 255, nullable=True),
        _text("seo_description", nullable=True),
        _pk("store_tool_pages"),
        _unique("store_tool_pages", "slug"),
        _unique("store_tool_pages", "product_key"),
        sa.ForeignKeyConstraint(["product_key"], ["products.id"], name="fk_store_tool_pages_product_key"),
        sa.CheckConstraint("tool_group IN ('clinical', 'management')", name="ck_store_tool_pages_tool_group"),
        sa.CheckConstraint("state IN ('live', 'coming_soon', 'hidden')", name="ck_store_tool_pages_state"),
        sa.CheckConstraint(
            "state <> 'live' OR product_key IS NOT NULL", name="ck_store_tool_pages_live_needs_product"
        ),
    )

    for table in ("store_categories", "store_brands"):
        op.create_table(
            table,
            _id(),
            *_stamps(),
            _str("name", 120),
            _str("slug", 120),
            *([_str("country_code", 2, nullable=True)] if table == "store_brands" else []),
            _int("sort_order", "0"),
            _bool("is_active", "true"),
            _pk(table),
            _unique(table, "slug"),
        )

    op.create_table(
        "store_products",
        _id(),
        *_stamps(),
        _str("slug", 160),
        _str("name", 255),
        _uuid("category_id", nullable=False),
        _uuid("brand_id", nullable=True),
        _text("summary", nullable=True),
        _text("description", nullable=True),
        _money("price_paise", nullable=True),
        sa.Column("gst_rate", sa.Numeric(5, 2), nullable=True),
        _money("total_paise", nullable=True),
        _str("currency", 3, default="INR"),
        _str("hsn_code", 8, nullable=True),
        _json_list("images"),
        _json_list("specs"),
        _str("stock_state", 20, default="in_stock"),
        _bool("is_published", "false"),
        _int("sort_order", "0"),
        _str("seo_title", 255, nullable=True),
        _text("seo_description", nullable=True),
        _pk("store_products"),
        _unique("store_products", "slug"),
        sa.ForeignKeyConstraint(["category_id"], ["store_categories.id"], name="fk_store_products_category_id"),
        sa.ForeignKeyConstraint(["brand_id"], ["store_brands.id"], name="fk_store_products_brand_id"),
        sa.CheckConstraint(
            "stock_state IN ('in_stock', 'made_to_order', 'out_of_stock')",
            name="ck_store_products_stock_state",
        ),
        sa.CheckConstraint(
            "(price_paise IS NULL AND gst_rate IS NULL AND total_paise IS NULL) OR "
            "(price_paise IS NOT NULL AND gst_rate IS NOT NULL AND total_paise IS NOT NULL)",
            name="ck_store_products_price_all_or_none",
        ),
        sa.CheckConstraint("price_paise > 0", name="ck_store_products_price_positive"),
        sa.CheckConstraint("total_paise >= price_paise", name="ck_store_products_total_ge_price"),
        sa.CheckConstraint("gst_rate BETWEEN 0 AND 100", name="ck_store_products_gst_rate_range"),
    )
    op.create_index("ix_store_products_category_id", "store_products", ["category_id"])
    op.create_index("ix_store_products_brand_id", "store_products", ["brand_id"])
    op.create_index("ix_store_products_is_published_sort_order", "store_products", ["is_published", "sort_order"])

    op.create_table(
        "content_posts",
        _id(),
        *_stamps(),
        _str("kind", 20),
        _str("slug", 160),
        _str("title", 255),
        _text("summary", nullable=False),
        _str("topic", 80),
        _str("reader", 120, nullable=True),
        _str("author_name", 120, nullable=True),
        _int("read_minutes", "1"),
        _text("cover_image_path", nullable=True),
        _str("cover_alt", 255, nullable=True),
        _json_list("blocks"),
        _json_list("questions"),
        _str("seo_title", 255, nullable=True),
        _text("seo_description", nullable=True),
        _str("status", 20, default="draft"),
        _time("published_at"),
        _uuid("created_by_operator_id", nullable=True),
        _pk("content_posts"),
        _unique("content_posts", "slug"),
        sa.ForeignKeyConstraint(
            ["created_by_operator_id"],
            ["platform_operators.id"],
            name="fk_content_posts_created_by_operator_id",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("kind IN ('article', 'newsletter')", name="ck_content_posts_kind"),
        sa.CheckConstraint("status IN ('draft', 'published')", name="ck_content_posts_status"),
        sa.CheckConstraint("read_minutes >= 1", name="ck_content_posts_read_minutes_min"),
        sa.CheckConstraint(
            "status <> 'published' OR published_at IS NOT NULL",
            name="ck_content_posts_published_needs_time",
        ),
    )
    op.create_index("ix_content_posts_status_published_at", "content_posts", ["status", "published_at"])
    op.create_index("ix_content_posts_created_by_operator_id", "content_posts", ["created_by_operator_id"])

    op.create_table(
        "store_site_items",
        _id(),
        *_stamps(),
        _str("kind", 20),
        _str("title", 255),
        _text("text", nullable=True),
        _text("url", nullable=True),
        _str("button_label", 60, nullable=True),
        _time("starts_at"),
        _time("ends_at"),
        _bool("is_active", "false"),
        _int("sort_order", "0"),
        _pk("store_site_items"),
        sa.CheckConstraint("kind IN ('website', 'banner')", name="ck_store_site_items_kind"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_store_site_items_ends_after_starts"),
    )

    op.create_table(
        "newsletter_signups",
        _id(),
        *_stamps(),
        _str("email", 255),
        _time("consent_at", nullable=False),
        _str("source", 40, nullable=True),
        _str("unsubscribe_token", 64),
        _time("unsubscribed_at"),
        _pk("newsletter_signups"),
        _unique("newsletter_signups", "email"),
        _unique("newsletter_signups", "unsubscribe_token"),
        sa.CheckConstraint("email = lower(email)", name="ck_newsletter_signups_email_lower"),
    )

    op.create_table(
        "store_orders",
        _id(),
        *_stamps(),
        _str("order_number", 20),
        _uuid("clinic_id", nullable=True),
        _uuid("created_by_user_id", nullable=True),
        _str("buyer_name", 255),
        _str("buyer_email", 255),
        _str("buyer_phone", 32),
        _str("buyer_gstin", 15, nullable=True),
        _text("address_line", nullable=False),
        _str("city", 120),
        _str("state", 120),
        _str("pincode", 6),
        _money("taxable_paise"),
        _money("gst_paise"),
        _money("shipping_paise", default="0"),
        _money("total_paise"),
        _money("refunded_paise", default="0"),
        _str("currency", 3, default="INR"),
        _str("status", 24, default="created"),
        _str("fulfilment_status", 20, default="new"),
        _str("razorpay_order_id", 64, nullable=True),
        _str("razorpay_payment_id", 64, nullable=True),
        _time("paid_at"),
        _time("expires_at"),
        _text("last_error", nullable=True),
        _pk("store_orders"),
        _unique("store_orders", "order_number"),
        _unique("store_orders", "razorpay_order_id"),
        _unique("store_orders", "razorpay_payment_id"),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"], name="fk_store_orders_clinic_id"),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_store_orders_created_by_user_id",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "status IN ('created', 'paid', 'failed', 'expired', 'cancelled', 'refunded')",
            name="ck_store_orders_status",
        ),
        sa.CheckConstraint(
            "fulfilment_status IN ('new', 'packed', 'shipped', 'delivered', 'cancelled')",
            name="ck_store_orders_fulfilment_status",
        ),
        sa.CheckConstraint(
            "taxable_paise + gst_paise + shipping_paise = total_paise", name="ck_store_orders_total_matches"
        ),
        sa.CheckConstraint(
            "taxable_paise >= 0 AND gst_paise >= 0 AND shipping_paise >= 0",
            name="ck_store_orders_amounts_non_negative",
        ),
        sa.CheckConstraint("total_paise > 0", name="ck_store_orders_total_positive"),
        sa.CheckConstraint(
            "refunded_paise >= 0 AND refunded_paise <= total_paise", name="ck_store_orders_refunded_range"
        ),
        sa.CheckConstraint(
            "status NOT IN ('paid', 'refunded') OR razorpay_payment_id IS NOT NULL",
            name="ck_store_orders_paid_needs_payment",
        ),
    )
    op.create_index("ix_store_orders_clinic_id", "store_orders", ["clinic_id"])
    op.create_index("ix_store_orders_created_by_user_id", "store_orders", ["created_by_user_id"])
    op.create_index("ix_store_orders_status_created_at", "store_orders", ["status", "created_at"])

    op.create_table(
        "store_order_items",
        _id(),
        *_stamps(),
        _uuid("order_id", nullable=False),
        _uuid("product_id", nullable=True),
        _str("product_name", 255),
        _str("product_slug", 160),
        _str("hsn_code", 8, nullable=True),
        _int("quantity"),
        _money("unit_price_paise"),
        sa.Column("gst_rate", sa.Numeric(5, 2), nullable=False),
        _money("line_total_paise"),
        _pk("store_order_items"),
        sa.ForeignKeyConstraint(
            ["order_id"], ["store_orders.id"], name="fk_store_order_items_order_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["store_products.id"], name="fk_store_order_items_product_id", ondelete="SET NULL"
        ),
        sa.CheckConstraint("quantity >= 1", name="ck_store_order_items_quantity_min"),
        sa.CheckConstraint(
            "unit_price_paise >= 0 AND line_total_paise >= 0",
            name="ck_store_order_items_amounts_non_negative",
        ),
    )
    op.create_index("ix_store_order_items_order_id", "store_order_items", ["order_id"])
    op.create_index("ix_store_order_items_product_id", "store_order_items", ["product_id"])

    op.create_table(
        "login_invites",
        _uuid("user_id", nullable=False),
        _time("expires_at", nullable=False),
        _time("sent_at"),
        _int("attempts", "0"),
        _str("last_error", 64, nullable=True),
        *_stamps(),
        _pk("login_invites", "user_id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_login_invites_user_id", ondelete="CASCADE"),
    )

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def _guard() -> None:
    """Refuse the downgrade if a real money record exists. Runs before any change."""
    if (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM store_orders "
                "WHERE status IN ('paid', 'refunded') OR razorpay_payment_id IS NOT NULL)"
            )
        )
        .scalar()
    ):
        raise RuntimeError(
            "mktstore20261223 stopped: paid records exist in store_orders. "
            "Downgrading would delete them. Nothing was changed."
        )


def downgrade() -> None:
    _guard()
    for table in reversed(TABLES):
        op.drop_table(table)
