"""AV Suite's own subscriptions: clinics paying AV for access (roadmap row 4.2).

Not to be confused with the CRM patient payments: the table "payments" and the
class Payment (models/billing.py) belong to the CRM, and Invoice finds Payment
by name. The classes here are therefore all prefixed (SubscriptionPayment,
SubscriptionInvoice, ...). Never create a second class called Payment or Invoice.

Rules for every table in this file:

- Money is BigInteger paise, never float. Currency is a 3 letter code ("INR").
- Foreign keys to clinics, plans, subscriptions, payments and checkout sessions
  have no ondelete: a money record must never vanish by cascade, so a clinic
  that has one cannot be deleted. Foreign keys to users and platform operators
  are nullable and SET NULL.
- CHECK constraints cover only our own status values. The status columns that
  hold Razorpay's values (subscriptions, subscription_payments,
  subscription_refunds) have no CHECK on purpose: a new value from Razorpay must
  never make us lose an event.
- Every new table that points to a clinic, directly or through another new
  table, has its own clinic_id column (the demo reset on staging, tests/seed.py,
  deletes rows by clinic_id).
- Row level security is switched on in the migration, without policies.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDMixin


def _currency() -> Mapped[str]:
    return mapped_column(String(3), nullable=False, default="INR", server_default="INR")


class SubscriptionPlan(UUIDMixin, TimestampMixin, Base):
    """A plan a clinic can subscribe to.

    A price change is a new version of the plan; old subscribers keep theirs.
    Only one version of a slug is active at a time. total_paise is what Razorpay
    debits (price plus GST); product_ids are the products the plan entitles.

    origin tells a plan loaded by hand (listed and sold by its id) from one made
    for a cart of tools (services/subscriptions/cart.py), which is never listed
    and never sold by its id.
    """

    __tablename__ = "subscription_plans"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_subscription_plans"),
        UniqueConstraint("slug", "version", name="uq_subscription_plans_slug_version"),
        UniqueConstraint("razorpay_plan_id", name="uq_subscription_plans_razorpay_plan_id"),
        Index(
            "uq_subscription_plans_one_active_per_slug",
            "slug",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        CheckConstraint(
            "billing_period IN ('monthly', 'yearly')",
            name="ck_subscription_plans_billing_period",
        ),
        CheckConstraint("billing_interval >= 1", name="ck_subscription_plans_billing_interval_min"),
        CheckConstraint("version >= 1", name="ck_subscription_plans_version_min"),
        CheckConstraint("price_paise > 0", name="ck_subscription_plans_price_positive"),
        CheckConstraint("total_paise >= price_paise", name="ck_subscription_plans_total_ge_price"),
        CheckConstraint(
            "gst_rate BETWEEN 0 AND 100", name="ck_subscription_plans_gst_rate_range"
        ),
        CheckConstraint(
            "cardinality(product_ids) >= 1", name="ck_subscription_plans_product_ids_not_empty"
        ),
        CheckConstraint("origin IN ('hand_loaded', 'cart')", name="ck_subscription_plans_origin"),
    )

    slug: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    product_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String()).with_variant(JSON(), "sqlite"), nullable=False
    )
    billing_period: Mapped[str] = mapped_column(String(10), nullable=False)
    billing_interval: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = _currency()
    razorpay_plan_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    origin: Mapped[str] = mapped_column(
        String(16), nullable=False, default="hand_loaded", server_default="hand_loaded"
    )


class SubscriptionToolPrice(UUIDMixin, TimestampMixin, Base):
    """The price of one tool for one month or one year, before GST.

    Whole rupees, kept in paise. A price change is a new version; at most one
    version per tool and period is active. A tool without an active price is not
    sold on its own or in a cart.
    """

    __tablename__ = "subscription_tool_prices"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_subscription_tool_prices"),
        UniqueConstraint(
            "tool_key", "billing_period", "version", name="uq_subscription_tool_prices_version"
        ),
        Index(
            "uq_subscription_tool_prices_one_active",
            "tool_key",
            "billing_period",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        CheckConstraint(
            "billing_period IN ('monthly', 'yearly')",
            name="ck_subscription_tool_prices_billing_period",
        ),
        CheckConstraint(
            "price_paise > 0 AND price_paise % 100 = 0",
            name="ck_subscription_tool_prices_whole_rupees",
        ),
        CheckConstraint(
            "gst_rate BETWEEN 0 AND 100", name="ck_subscription_tool_prices_gst_rate_range"
        ),
        CheckConstraint("version >= 1", name="ck_subscription_tool_prices_version_min"),
    )

    tool_key: Mapped[str] = mapped_column(String(64), nullable=False)
    billing_period: Mapped[str] = mapped_column(String(10), nullable=False)
    price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    currency: Mapped[str] = _currency()
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )


class CheckoutSession(UUIDMixin, TimestampMixin, Base):
    """One attempt to pay for a plan, for a new clinic or an existing one.

    For a new clinic the sign-up details are kept here until the payment is
    confirmed; password_hash is a hash and is cleared once the clinic exists
    (a provisioned session cannot keep it). Status values are our own:
    created, paid, provisioned, paid_not_provisioned, failed, expired.
    """

    __tablename__ = "checkout_sessions"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_checkout_sessions"),
        UniqueConstraint(
            "razorpay_subscription_id", name="uq_checkout_sessions_razorpay_subscription_id"
        ),
        UniqueConstraint("razorpay_payment_id", name="uq_checkout_sessions_razorpay_payment_id"),
        CheckConstraint(
            "kind IN ('new_clinic', 'existing_clinic')", name="ck_checkout_sessions_kind"
        ),
        CheckConstraint(
            "status IN ('created', 'paid', 'provisioned', 'paid_not_provisioned', 'failed', 'expired')",
            name="ck_checkout_sessions_status",
        ),
        CheckConstraint("amount_paise > 0", name="ck_checkout_sessions_amount_positive"),
        CheckConstraint(
            "kind <> 'existing_clinic' OR clinic_id IS NOT NULL",
            name="ck_checkout_sessions_existing_clinic_needs_clinic",
        ),
        CheckConstraint(
            "status <> 'provisioned' OR password_hash IS NULL",
            name="ck_checkout_sessions_provisioned_no_password",
        ),
        # One open checkout per clinic. A partial index does not count as the
        # index of the clinic_id foreign key, so that one is separate below.
        Index(
            "uq_checkout_sessions_one_open_per_clinic",
            "clinic_id",
            unique=True,
            postgresql_where=text("status = 'created' AND clinic_id IS NOT NULL"),
        ),
        Index("ix_checkout_sessions_plan_id", "plan_id"),
        Index("ix_checkout_sessions_clinic_id", "clinic_id"),
        Index("ix_checkout_sessions_created_by_user_id", "created_by_user_id"),
        Index("ix_checkout_sessions_status_expires_at", "status", "expires_at"),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    plan_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("subscription_plans.id", name="fk_checkout_sessions_plan_id"),
        nullable=False,
    )
    clinic_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clinics.id", name="fk_checkout_sessions_clinic_id"),
        nullable=True,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "users.id", name="fk_checkout_sessions_created_by_user_id", ondelete="SET NULL"
        ),
        nullable=True,
    )
    clinic_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    owner_first_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    owner_last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    owner_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    owner_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    address_line: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pincode: Mapped[str | None] = mapped_column(String(6), nullable=True)
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = _currency()
    # What a cart of tools cost when it was bought (cart.Quote.view). Empty for
    # a checkout of a hand-loaded plan.
    price_breakdown: Mapped[dict | None] = mapped_column(
        JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"),
        nullable=True,
    )
    razorpay_subscription_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    razorpay_payment_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="created", server_default="created"
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    provisioned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# Not unique on purpose: a unique index would let a stranger block someone's
# email by starting a checkout with it.
Index("ix_checkout_sessions_owner_email_lower", func.lower(CheckoutSession.owner_email))


class Subscription(UUIDMixin, TimestampMixin, Base):
    """A clinic's Razorpay subscription to a plan. A clinic may have several."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_subscriptions"),
        UniqueConstraint(
            "razorpay_subscription_id", name="uq_subscriptions_razorpay_subscription_id"
        ),
        Index("ix_subscriptions_clinic_id_status", "clinic_id", "status"),
        Index("ix_subscriptions_plan_id", "plan_id"),
        Index("ix_subscriptions_current_end", "current_end"),
    )

    clinic_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clinics.id", name="fk_subscriptions_clinic_id"),
        nullable=False,
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("subscription_plans.id", name="fk_subscriptions_plan_id"),
        nullable=False,
    )
    razorpay_subscription_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # Razorpay's own value, no CHECK: a new status from Razorpay must be stored.
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    current_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubscriptionPayment(UUIDMixin, TimestampMixin, Base):
    """A payment Razorpay took for a subscription or a checkout session.

    clinic_id and subscription_id may be empty because money can arrive before
    the clinic exists (checkout status paid_not_provisioned); the checkout
    session is then the link. Never store card, UPI id, bank, email or phone
    here.
    """

    __tablename__ = "subscription_payments"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_subscription_payments"),
        UniqueConstraint(
            "razorpay_payment_id", name="uq_subscription_payments_razorpay_payment_id"
        ),
        CheckConstraint("amount_paise > 0", name="ck_subscription_payments_amount_positive"),
        CheckConstraint(
            "subscription_id IS NOT NULL OR checkout_session_id IS NOT NULL",
            name="ck_subscription_payments_has_parent",
        ),
        Index("ix_subscription_payments_clinic_id", "clinic_id"),
        Index("ix_subscription_payments_subscription_id", "subscription_id"),
        Index("ix_subscription_payments_checkout_session_id", "checkout_session_id"),
    )

    clinic_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clinics.id", name="fk_subscription_payments_clinic_id"),
        nullable=True,
    )
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("subscriptions.id", name="fk_subscription_payments_subscription_id"),
        nullable=True,
    )
    checkout_session_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("checkout_sessions.id", name="fk_subscription_payments_checkout_session_id"),
        nullable=True,
    )
    razorpay_payment_id: Mapped[str] = mapped_column(String(64), nullable=False)
    razorpay_invoice_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = _currency()
    # Razorpay's own value, no CHECK.
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class WebhookEvent(UUIDMixin, TimestampMixin, Base):
    """One webhook delivery, kept so that it is processed once and can be retried.

    There is deliberately no payload column: a payload holds the payer's contact
    data. Only its SHA-256 is kept, to tell a replay from a different event with
    the same id. event_type is Razorpay's own value, no CHECK.
    """

    __tablename__ = "webhook_events"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_webhook_events"),
        UniqueConstraint("provider", "event_id", name="uq_webhook_events_provider_event_id"),
        Index("ix_webhook_events_processed_at_received_at", "processed_at", "received_at"),
    )

    provider: Mapped[str] = mapped_column(
        String(20), nullable=False, default="razorpay", server_default="razorpay"
    )
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class SubscriptionInvoice(UUIDMixin, TimestampMixin, Base):
    """AV's GST invoice for one subscription payment.

    The buyer fields are a snapshot: later edits to the clinic must not change an
    invoice that was issued. The number comes from SubscriptionDocumentCounter
    (16 characters is the GST limit).
    """

    __tablename__ = "subscription_invoices"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_subscription_invoices"),
        UniqueConstraint("payment_id", name="uq_subscription_invoices_payment_id"),
        UniqueConstraint("number", name="uq_subscription_invoices_number"),
        CheckConstraint(
            "taxable_paise + cgst_paise + sgst_paise + igst_paise = total_paise",
            name="ck_subscription_invoices_total_matches",
        ),
        CheckConstraint(
            "igst_paise = 0 OR (cgst_paise = 0 AND sgst_paise = 0)",
            name="ck_subscription_invoices_one_tax_kind",
        ),
        CheckConstraint(
            "taxable_paise >= 0 AND cgst_paise >= 0 AND sgst_paise >= 0 "
            "AND igst_paise >= 0 AND total_paise >= 0",
            name="ck_subscription_invoices_amounts_non_negative",
        ),
        Index("ix_subscription_invoices_clinic_id", "clinic_id"),
    )

    clinic_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clinics.id", name="fk_subscription_invoices_clinic_id"),
        nullable=False,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("subscription_payments.id", name="fk_subscription_invoices_payment_id"),
        nullable=False,
    )
    number: Mapped[str] = mapped_column(String(16), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    buyer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    buyer_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    buyer_gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    place_of_supply: Mapped[str] = mapped_column(String(120), nullable=False)
    sac_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    taxable_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    cgst_paise: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )
    sgst_paise: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )
    igst_paise: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default=text("0")
    )
    total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = _currency()
    pdf_path: Mapped[str | None] = mapped_column(Text, nullable=True)


class SubscriptionRefund(UUIDMixin, TimestampMixin, Base):
    """A refund of a subscription payment. A payment may have several (partial)."""

    __tablename__ = "subscription_refunds"
    __table_args__ = (
        PrimaryKeyConstraint("id", name="pk_subscription_refunds"),
        UniqueConstraint(
            "razorpay_refund_id", name="uq_subscription_refunds_razorpay_refund_id"
        ),
        UniqueConstraint(
            "credit_note_number", name="uq_subscription_refunds_credit_note_number"
        ),
        CheckConstraint("amount_paise > 0", name="ck_subscription_refunds_amount_positive"),
        Index("ix_subscription_refunds_clinic_id", "clinic_id"),
        Index("ix_subscription_refunds_payment_id", "payment_id"),
        Index("ix_subscription_refunds_requested_by_operator_id", "requested_by_operator_id"),
    )

    clinic_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("clinics.id", name="fk_subscription_refunds_clinic_id"),
        nullable=True,
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("subscription_payments.id", name="fk_subscription_refunds_payment_id"),
        nullable=False,
    )
    razorpay_refund_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = _currency()
    # Razorpay's own value, no CHECK.
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    requested_by_operator_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "platform_operators.id",
            name="fk_subscription_refunds_requested_by_operator_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    credit_note_number: Mapped[str | None] = mapped_column(String(16), nullable=True)


class SubscriptionDocumentCounter(Base):
    """Last number given out for AV's own invoices and credit notes.

    One series for all clinics, so it cannot be document_counters (that table
    has clinic_id in its primary key). doc_type is for example "INV" or "CN";
    period is the Indian financial year, for example "2627". No id, no
    timestamps.
    """

    __tablename__ = "subscription_document_counters"
    __table_args__ = (
        PrimaryKeyConstraint("doc_type", "period", name="pk_subscription_document_counters"),
    )

    doc_type: Mapped[str] = mapped_column(String(8), primary_key=True)
    period: Mapped[str] = mapped_column(String(8), primary_key=True)
    last_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
