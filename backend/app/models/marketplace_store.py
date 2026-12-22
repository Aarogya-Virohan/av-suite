"""Public marketplace: tool pages, equipment store, content and login invites.

Not to be confused with models/product.py: "products" there are AV Suite's own
tools. StoreProduct is a physical item sold in the store. Class names start with
Store, Content, Newsletter or Login; never add a class called Payment, Invoice
or Product (other models are found by name).

Money is BigInteger paise, never float. Row level security is switched on in the
migration, without policies.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    text as sql_text,  # StoreSiteItem has a column called "text"
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDMixin

_JSON = JSON().with_variant(JSONB, "postgresql")


def _json_list() -> Mapped[list[Any]]:
    return mapped_column(_JSON, nullable=False, default=list, server_default=sql_text("'[]'"))


def _flag(default: bool) -> Mapped[bool]:
    return mapped_column(
        Boolean, nullable=False, default=default, server_default=sql_text("true" if default else "false")
    )


def _number(default: int) -> Mapped[int]:
    return mapped_column(Integer, nullable=False, default=default, server_default=sql_text(str(default)))


def _choice(length: int, default: str) -> Mapped[str]:
    return mapped_column(String(length), nullable=False, default=default, server_default=default)


class StoreToolPage(UUIDMixin, TimestampMixin, Base):
    """The public page of one AV tool. A live page must name its product."""

    __tablename__ = "store_tool_pages"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_store_tool_pages"),
        UniqueConstraint("slug", name="uq_store_tool_pages_slug"),
        UniqueConstraint("product_key", name="uq_store_tool_pages_product_key"),
        CheckConstraint("tool_group IN ('clinical', 'management')", name="ck_store_tool_pages_tool_group"),
        CheckConstraint("state IN ('live', 'coming_soon', 'hidden')", name="ck_store_tool_pages_state"),
        CheckConstraint(
            "state <> 'live' OR product_key IS NOT NULL", name="ck_store_tool_pages_live_needs_product"
        ),
    )

    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    product_key: Mapped[str | None] = mapped_column(
        String(80), ForeignKey("products.id", name="fk_store_tool_pages_product_key"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    tool_group: Mapped[str] = mapped_column(String(20), nullable=False)
    verb: Mapped[str | None] = mapped_column(String(60), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    outcomes: Mapped[list[Any]] = _json_list()
    image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_dark: Mapped[bool] = _flag(False)
    state: Mapped[str] = _choice(20, "coming_soon")
    sort_order: Mapped[int] = _number(0)
    seo_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    seo_description: Mapped[str | None] = mapped_column(Text, nullable=True)


class StoreCategory(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "store_categories"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_store_categories"),
        UniqueConstraint("slug", name="uq_store_categories_slug"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    sort_order: Mapped[int] = _number(0)
    is_active: Mapped[bool] = _flag(True)


class StoreBrand(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "store_brands"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_store_brands"),
        UniqueConstraint("slug", name="uq_store_brands_slug"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    country_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    sort_order: Mapped[int] = _number(0)
    is_active: Mapped[bool] = _flag(True)


class StoreProduct(UUIDMixin, TimestampMixin, Base):
    """A physical item. price_paise is before GST, total_paise is what the buyer
    pays; the three price columns are set together or not at all."""

    __tablename__ = "store_products"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_store_products"),
        UniqueConstraint("slug", name="uq_store_products_slug"),
        CheckConstraint(
            "stock_state IN ('in_stock', 'made_to_order', 'out_of_stock')",
            name="ck_store_products_stock_state",
        ),
        CheckConstraint(
            "(price_paise IS NULL AND gst_rate IS NULL AND total_paise IS NULL) OR "
            "(price_paise IS NOT NULL AND gst_rate IS NOT NULL AND total_paise IS NOT NULL)",
            name="ck_store_products_price_all_or_none",
        ),
        CheckConstraint("price_paise > 0", name="ck_store_products_price_positive"),
        CheckConstraint("total_paise >= price_paise", name="ck_store_products_total_ge_price"),
        CheckConstraint("gst_rate BETWEEN 0 AND 100", name="ck_store_products_gst_rate_range"),
        Index("ix_store_products_category_id", "category_id"),
        Index("ix_store_products_brand_id", "brand_id"),
        Index("ix_store_products_is_published_sort_order", "is_published", "sort_order"),
    )

    slug: Mapped[str] = mapped_column(String(160), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("store_categories.id", name="fk_store_products_category_id"),
        nullable=False,
    )
    brand_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("store_brands.id", name="fk_store_products_brand_id"),
        nullable=True,
    )
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    price_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    gst_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    total_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    currency: Mapped[str] = _choice(3, "INR")
    hsn_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    images: Mapped[list[Any]] = _json_list()
    specs: Mapped[list[Any]] = _json_list()
    stock_state: Mapped[str] = _choice(20, "in_stock")
    is_published: Mapped[bool] = _flag(False)
    sort_order: Mapped[int] = _number(0)
    seo_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    seo_description: Mapped[str | None] = mapped_column(Text, nullable=True)


class ContentPost(UUIDMixin, TimestampMixin, Base):
    """An article or a newsletter issue. blocks hold plain text, never HTML."""

    __tablename__ = "content_posts"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_content_posts"),
        UniqueConstraint("slug", name="uq_content_posts_slug"),
        CheckConstraint("kind IN ('article', 'newsletter')", name="ck_content_posts_kind"),
        CheckConstraint("status IN ('draft', 'published')", name="ck_content_posts_status"),
        CheckConstraint("read_minutes >= 1", name="ck_content_posts_read_minutes_min"),
        CheckConstraint(
            "status <> 'published' OR published_at IS NOT NULL",
            name="ck_content_posts_published_needs_time",
        ),
        Index("ix_content_posts_status_published_at", "status", "published_at"),
        Index("ix_content_posts_created_by_operator_id", "created_by_operator_id"),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    slug: Mapped[str] = mapped_column(String(160), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    topic: Mapped[str] = mapped_column(String(80), nullable=False)
    reader: Mapped[str | None] = mapped_column(String(120), nullable=True)
    author_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    read_minutes: Mapped[int] = _number(1)
    cover_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_alt: Mapped[str | None] = mapped_column(String(255), nullable=True)
    blocks: Mapped[list[Any]] = _json_list()
    questions: Mapped[list[Any]] = _json_list()
    seo_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    seo_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = _choice(20, "draft")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_operator_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "platform_operators.id", name="fk_content_posts_created_by_operator_id", ondelete="SET NULL"
        ),
        nullable=True,
    )


class StoreSiteItem(UUIDMixin, TimestampMixin, Base):
    """A website link or a banner shown on the public site."""

    __tablename__ = "store_site_items"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_store_site_items"),
        CheckConstraint("kind IN ('website', 'banner')", name="ck_store_site_items_kind"),
        CheckConstraint("ends_at > starts_at", name="ck_store_site_items_ends_after_starts"),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    button_label: Mapped[str | None] = mapped_column(String(60), nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = _flag(False)
    sort_order: Mapped[int] = _number(0)


class NewsletterSignup(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "newsletter_signups"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_newsletter_signups"),
        UniqueConstraint("email", name="uq_newsletter_signups_email"),
        UniqueConstraint("unsubscribe_token", name="uq_newsletter_signups_unsubscribe_token"),
        CheckConstraint("email = lower(email)", name="ck_newsletter_signups_email_lower"),
    )

    email: Mapped[str] = mapped_column(String(255), nullable=False)
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str | None] = mapped_column(String(40), nullable=True)
    unsubscribe_token: Mapped[str] = mapped_column(String(64), nullable=False)
    unsubscribed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StoreOrder(UUIDMixin, TimestampMixin, Base):
    """One equipment order. clinic_id is empty for a buyer without a clinic."""

    __tablename__ = "store_orders"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_store_orders"),
        UniqueConstraint("order_number", name="uq_store_orders_order_number"),
        UniqueConstraint("razorpay_order_id", name="uq_store_orders_razorpay_order_id"),
        UniqueConstraint("razorpay_payment_id", name="uq_store_orders_razorpay_payment_id"),
        CheckConstraint(
            "status IN ('created', 'paid', 'failed', 'expired', 'cancelled', 'refunded')",
            name="ck_store_orders_status",
        ),
        CheckConstraint(
            "fulfilment_status IN ('new', 'packed', 'shipped', 'delivered', 'cancelled')",
            name="ck_store_orders_fulfilment_status",
        ),
        CheckConstraint(
            "taxable_paise + gst_paise + shipping_paise = total_paise", name="ck_store_orders_total_matches"
        ),
        CheckConstraint(
            "taxable_paise >= 0 AND gst_paise >= 0 AND shipping_paise >= 0",
            name="ck_store_orders_amounts_non_negative",
        ),
        CheckConstraint("total_paise > 0", name="ck_store_orders_total_positive"),
        CheckConstraint(
            "refunded_paise >= 0 AND refunded_paise <= total_paise", name="ck_store_orders_refunded_range"
        ),
        CheckConstraint(
            "status NOT IN ('paid', 'refunded') OR razorpay_payment_id IS NOT NULL",
            name="ck_store_orders_paid_needs_payment",
        ),
        Index("ix_store_orders_clinic_id", "clinic_id"),
        Index("ix_store_orders_created_by_user_id", "created_by_user_id"),
        Index("ix_store_orders_status_created_at", "status", "created_at"),
    )

    order_number: Mapped[str] = mapped_column(String(20), nullable=False)
    clinic_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("clinics.id", name="fk_store_orders_clinic_id"), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", name="fk_store_orders_created_by_user_id", ondelete="SET NULL"),
        nullable=True,
    )
    buyer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    buyer_email: Mapped[str] = mapped_column(String(255), nullable=False)
    buyer_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    buyer_gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    address_line: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str] = mapped_column(String(120), nullable=False)
    pincode: Mapped[str] = mapped_column(String(6), nullable=False)
    taxable_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gst_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    shipping_paise: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=sql_text("0")
    )
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    refunded_paise: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=sql_text("0")
    )
    currency: Mapped[str] = _choice(3, "INR")
    status: Mapped[str] = _choice(24, "created")
    fulfilment_status: Mapped[str] = _choice(20, "new")
    razorpay_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class StoreOrderItem(UUIDMixin, TimestampMixin, Base):
    """What was bought, copied at the time of the order."""

    __tablename__ = "store_order_items"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_store_order_items"),
        CheckConstraint("quantity >= 1", name="ck_store_order_items_quantity_min"),
        CheckConstraint(
            "unit_price_paise >= 0 AND line_total_paise >= 0",
            name="ck_store_order_items_amounts_non_negative",
        ),
        Index("ix_store_order_items_order_id", "order_id"),
        Index("ix_store_order_items_product_id", "product_id"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("store_orders.id", name="fk_store_order_items_order_id", ondelete="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("store_products.id", name="fk_store_order_items_product_id", ondelete="SET NULL"),
        nullable=True,
    )
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    product_slug: Mapped[str] = mapped_column(String(160), nullable=False)
    hsn_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    line_total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)


class LoginInvite(TimestampMixin, Base):
    """The 72 hour life of a mailed temporary password. A user without a row has
    no expiry. Never add a password, hash or token column here."""

    __tablename__ = "login_invites"
    __table_args__ = (PrimaryKeyConstraint("user_id", name="pk_login_invites"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", name="fk_login_invites_user_id", ondelete="CASCADE"),
        primary_key=True,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = _number(0)
    last_error: Mapped[str | None] = mapped_column(String(64), nullable=True)
