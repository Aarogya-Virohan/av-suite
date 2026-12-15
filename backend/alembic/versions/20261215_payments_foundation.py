"""Payments foundation: tables for AV Suite's own subscriptions (15 Dec 2026)

Revision ID: paymig20261215
Revises: elhide20261214
Create Date: 2026-12-15

Roadmap row 4.2. Database foundation for clinics paying AV for a subscription.
Nothing changes for any user: no route, service or screen uses these tables yet
and no plan or other row is added (plans are data, added later).

Upgrade:

- adds 'purchase' to the Postgres enum entitlement_source (used by one column,
  workspace_products.source),
- creates 8 tables: subscription_plans, checkout_sessions, subscriptions,
  subscription_payments, webhook_events, subscription_invoices,
  subscription_refunds, subscription_document_counters,
- switches row level security on for each of them, without a policy and without
  FORCE (the app role owns the tables, so the app is not affected).

Downgrade stops, before changing anything, if a real money record exists (see
_guard). Otherwise it drops the 8 tables and rebuilds entitlement_source without
'purchase'.

Roll back by name: `alembic downgrade elhide20261214`. Once real purchases
exist, do not downgrade (the guard will refuse), and code without
EntitlementSource.PURCHASE cannot read a 'purchase' row.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "paymig20261215"
down_revision: Union[str, Sequence[str], None] = "elhide20261214"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Parents first. Downgrade drops them in reverse.
TABLES: tuple[str, ...] = (
    "subscription_plans",
    "checkout_sessions",
    "subscriptions",
    "subscription_payments",
    "webhook_events",
    "subscription_invoices",
    "subscription_refunds",
    "subscription_document_counters",
)


def _id() -> sa.Column:
    return sa.Column("id", pg.UUID(as_uuid=True), nullable=False)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def _currency() -> sa.Column:
    return sa.Column("currency", sa.String(length=3), server_default="INR", nullable=False)


def _uuid(name: str, nullable: bool) -> sa.Column:
    return sa.Column(name, pg.UUID(as_uuid=True), nullable=nullable)


def upgrade() -> None:
    # a. New enum label. Plain op.execute, not autocommit_block: if anything below
    #    fails, everything rolls back together. Postgres allows ADD VALUE inside a
    #    transaction as long as the new label is not USED in the same transaction,
    #    so no index, check, default or row in this migration may mention it.
    op.execute("ALTER TYPE entitlement_source ADD VALUE IF NOT EXISTS 'purchase'")

    # b. Tables, parents first.
    op.create_table(
        "subscription_plans",
        _id(),
        *_stamps(),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("product_ids", sa.ARRAY(sa.String()), nullable=False),
        sa.Column("billing_period", sa.String(length=10), nullable=False),
        sa.Column("billing_interval", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("gst_rate", sa.Numeric(5, 2), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        _currency(),
        sa.Column("razorpay_plan_id", sa.String(length=64), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_plans"),
        sa.UniqueConstraint("slug", "version", name="uq_subscription_plans_slug_version"),
        sa.UniqueConstraint("razorpay_plan_id", name="uq_subscription_plans_razorpay_plan_id"),
        sa.CheckConstraint(
            "billing_period IN ('monthly', 'yearly')", name="ck_subscription_plans_billing_period"
        ),
        sa.CheckConstraint("billing_interval >= 1", name="ck_subscription_plans_billing_interval_min"),
        sa.CheckConstraint("version >= 1", name="ck_subscription_plans_version_min"),
        sa.CheckConstraint("price_paise > 0", name="ck_subscription_plans_price_positive"),
        sa.CheckConstraint("total_paise >= price_paise", name="ck_subscription_plans_total_ge_price"),
        sa.CheckConstraint("gst_rate BETWEEN 0 AND 100", name="ck_subscription_plans_gst_rate_range"),
        sa.CheckConstraint(
            "cardinality(product_ids) >= 1", name="ck_subscription_plans_product_ids_not_empty"
        ),
    )
    op.create_index(
        "uq_subscription_plans_one_active_per_slug",
        "subscription_plans",
        ["slug"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )

    op.create_table(
        "checkout_sessions",
        _id(),
        *_stamps(),
        sa.Column("kind", sa.String(length=20), nullable=False),
        _uuid("plan_id", nullable=False),
        _uuid("clinic_id", nullable=True),
        _uuid("created_by_user_id", nullable=True),
        sa.Column("clinic_name", sa.String(length=255), nullable=True),
        sa.Column("owner_first_name", sa.String(length=100), nullable=True),
        sa.Column("owner_last_name", sa.String(length=100), nullable=True),
        sa.Column("owner_email", sa.String(length=255), nullable=True),
        sa.Column("owner_phone", sa.String(length=32), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("address_line", sa.Text(), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("state", sa.String(length=120), nullable=True),
        sa.Column("pincode", sa.String(length=6), nullable=True),
        sa.Column("gstin", sa.String(length=15), nullable=True),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        _currency(),
        sa.Column("razorpay_subscription_id", sa.String(length=64), nullable=True),
        sa.Column("razorpay_payment_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="created", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provisioned_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_checkout_sessions"),
        sa.ForeignKeyConstraint(["plan_id"], ["subscription_plans.id"], name="fk_checkout_sessions_plan_id"),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"], name="fk_checkout_sessions_clinic_id"),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_checkout_sessions_created_by_user_id",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "razorpay_subscription_id", name="uq_checkout_sessions_razorpay_subscription_id"
        ),
        sa.UniqueConstraint("razorpay_payment_id", name="uq_checkout_sessions_razorpay_payment_id"),
        sa.CheckConstraint("kind IN ('new_clinic', 'existing_clinic')", name="ck_checkout_sessions_kind"),
        sa.CheckConstraint(
            "status IN ('created', 'paid', 'provisioned', 'paid_not_provisioned', 'failed', 'expired')",
            name="ck_checkout_sessions_status",
        ),
        sa.CheckConstraint("amount_paise > 0", name="ck_checkout_sessions_amount_positive"),
        sa.CheckConstraint(
            "kind <> 'existing_clinic' OR clinic_id IS NOT NULL",
            name="ck_checkout_sessions_existing_clinic_needs_clinic",
        ),
        sa.CheckConstraint(
            "status <> 'provisioned' OR password_hash IS NULL",
            name="ck_checkout_sessions_provisioned_no_password",
        ),
    )
    # One open checkout per clinic.
    op.create_index(
        "uq_checkout_sessions_one_open_per_clinic",
        "checkout_sessions",
        ["clinic_id"],
        unique=True,
        postgresql_where=sa.text("status = 'created' AND clinic_id IS NOT NULL"),
    )
    op.create_index("ix_checkout_sessions_plan_id", "checkout_sessions", ["plan_id"])
    # The partial index above does not count as the index of the clinic_id foreign key.
    op.create_index("ix_checkout_sessions_clinic_id", "checkout_sessions", ["clinic_id"])
    op.create_index("ix_checkout_sessions_created_by_user_id", "checkout_sessions", ["created_by_user_id"])
    op.create_index("ix_checkout_sessions_status_expires_at", "checkout_sessions", ["status", "expires_at"])
    # Not unique on purpose: a unique index would let a stranger block someone's email.
    op.create_index(
        "ix_checkout_sessions_owner_email_lower",
        "checkout_sessions",
        [sa.text("lower(owner_email)")],
    )

    op.create_table(
        "subscriptions",
        _id(),
        *_stamps(),
        _uuid("clinic_id", nullable=False),
        _uuid("plan_id", nullable=False),
        sa.Column("razorpay_subscription_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("current_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_at_period_end", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_subscriptions"),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"], name="fk_subscriptions_clinic_id"),
        sa.ForeignKeyConstraint(["plan_id"], ["subscription_plans.id"], name="fk_subscriptions_plan_id"),
        sa.UniqueConstraint(
            "razorpay_subscription_id", name="uq_subscriptions_razorpay_subscription_id"
        ),
    )
    op.create_index("ix_subscriptions_clinic_id_status", "subscriptions", ["clinic_id", "status"])
    op.create_index("ix_subscriptions_plan_id", "subscriptions", ["plan_id"])
    op.create_index("ix_subscriptions_current_end", "subscriptions", ["current_end"])

    op.create_table(
        "subscription_payments",
        _id(),
        *_stamps(),
        _uuid("clinic_id", nullable=True),
        _uuid("subscription_id", nullable=True),
        _uuid("checkout_session_id", nullable=True),
        sa.Column("razorpay_payment_id", sa.String(length=64), nullable=False),
        sa.Column("razorpay_invoice_id", sa.String(length=64), nullable=True),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        _currency(),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_payments"),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"], name="fk_subscription_payments_clinic_id"),
        sa.ForeignKeyConstraint(
            ["subscription_id"], ["subscriptions.id"], name="fk_subscription_payments_subscription_id"
        ),
        sa.ForeignKeyConstraint(
            ["checkout_session_id"],
            ["checkout_sessions.id"],
            name="fk_subscription_payments_checkout_session_id",
        ),
        sa.UniqueConstraint(
            "razorpay_payment_id", name="uq_subscription_payments_razorpay_payment_id"
        ),
        sa.CheckConstraint("amount_paise > 0", name="ck_subscription_payments_amount_positive"),
        sa.CheckConstraint(
            "subscription_id IS NOT NULL OR checkout_session_id IS NOT NULL",
            name="ck_subscription_payments_has_parent",
        ),
    )
    op.create_index("ix_subscription_payments_clinic_id", "subscription_payments", ["clinic_id"])
    op.create_index("ix_subscription_payments_subscription_id", "subscription_payments", ["subscription_id"])
    op.create_index(
        "ix_subscription_payments_checkout_session_id", "subscription_payments", ["checkout_session_id"]
    )

    op.create_table(
        "webhook_events",
        _id(),
        *_stamps(),
        sa.Column("provider", sa.String(length=20), server_default="razorpay", nullable=False),
        sa.Column("event_id", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=True),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_webhook_events"),
        sa.UniqueConstraint("provider", "event_id", name="uq_webhook_events_provider_event_id"),
    )
    op.create_index(
        "ix_webhook_events_processed_at_received_at", "webhook_events", ["processed_at", "received_at"]
    )

    op.create_table(
        "subscription_invoices",
        _id(),
        *_stamps(),
        _uuid("clinic_id", nullable=False),
        _uuid("payment_id", nullable=False),
        sa.Column("number", sa.String(length=16), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("buyer_name", sa.String(length=255), nullable=False),
        sa.Column("buyer_address", sa.Text(), nullable=True),
        sa.Column("buyer_gstin", sa.String(length=15), nullable=True),
        sa.Column("place_of_supply", sa.String(length=120), nullable=False),
        sa.Column("sac_code", sa.String(length=8), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("taxable_paise", sa.BigInteger(), nullable=False),
        sa.Column("gst_rate", sa.Numeric(5, 2), nullable=False),
        sa.Column("cgst_paise", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("sgst_paise", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("igst_paise", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        _currency(),
        sa.Column("pdf_path", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_invoices"),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"], name="fk_subscription_invoices_clinic_id"),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["subscription_payments.id"], name="fk_subscription_invoices_payment_id"
        ),
        sa.UniqueConstraint("payment_id", name="uq_subscription_invoices_payment_id"),
        sa.UniqueConstraint("number", name="uq_subscription_invoices_number"),
        sa.CheckConstraint(
            "taxable_paise + cgst_paise + sgst_paise + igst_paise = total_paise",
            name="ck_subscription_invoices_total_matches",
        ),
        sa.CheckConstraint(
            "igst_paise = 0 OR (cgst_paise = 0 AND sgst_paise = 0)",
            name="ck_subscription_invoices_one_tax_kind",
        ),
        sa.CheckConstraint(
            "taxable_paise >= 0 AND cgst_paise >= 0 AND sgst_paise >= 0 "
            "AND igst_paise >= 0 AND total_paise >= 0",
            name="ck_subscription_invoices_amounts_non_negative",
        ),
    )
    op.create_index("ix_subscription_invoices_clinic_id", "subscription_invoices", ["clinic_id"])

    op.create_table(
        "subscription_refunds",
        _id(),
        *_stamps(),
        _uuid("clinic_id", nullable=True),
        _uuid("payment_id", nullable=False),
        sa.Column("razorpay_refund_id", sa.String(length=64), nullable=True),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        _currency(),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        _uuid("requested_by_operator_id", nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("credit_note_number", sa.String(length=16), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_subscription_refunds"),
        sa.ForeignKeyConstraint(["clinic_id"], ["clinics.id"], name="fk_subscription_refunds_clinic_id"),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["subscription_payments.id"], name="fk_subscription_refunds_payment_id"
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_operator_id"],
            ["platform_operators.id"],
            name="fk_subscription_refunds_requested_by_operator_id",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("razorpay_refund_id", name="uq_subscription_refunds_razorpay_refund_id"),
        sa.UniqueConstraint("credit_note_number", name="uq_subscription_refunds_credit_note_number"),
        sa.CheckConstraint("amount_paise > 0", name="ck_subscription_refunds_amount_positive"),
    )
    op.create_index("ix_subscription_refunds_clinic_id", "subscription_refunds", ["clinic_id"])
    op.create_index("ix_subscription_refunds_payment_id", "subscription_refunds", ["payment_id"])
    op.create_index(
        "ix_subscription_refunds_requested_by_operator_id",
        "subscription_refunds",
        ["requested_by_operator_id"],
    )

    op.create_table(
        "subscription_document_counters",
        sa.Column("doc_type", sa.String(length=8), nullable=False),
        sa.Column("period", sa.String(length=8), nullable=False),
        sa.Column("last_number", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.PrimaryKeyConstraint("doc_type", "period", name="pk_subscription_document_counters"),
    )

    # c. Row level security on, no policy, no FORCE.
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def _guard() -> None:
    """Refuse the downgrade if a real money record exists. Runs before any change."""
    bind = op.get_bind()
    found: list[str] = []
    for table in ("subscriptions", "subscription_payments", "subscription_invoices", "subscription_refunds"):
        if bind.execute(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table})")).scalar():
            found.append(table)
    if bind.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM workspace_products WHERE source::text = 'purchase')")
    ).scalar():
        found.append("workspace_products (source purchase)")
    if bind.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM checkout_sessions "
            "WHERE status IN ('paid', 'provisioned', 'paid_not_provisioned'))"
        )
    ).scalar():
        found.append("checkout_sessions (status paid, provisioned or paid_not_provisioned)")
    if found:
        raise RuntimeError(
            "paymig20261215 stopped: real purchase records exist in "
            + ", ".join(found)
            + ". Downgrading would delete them. Nothing was changed."
        )


def downgrade() -> None:
    # a. Guard, before any change.
    _guard()

    # b. Drop the 8 tables, children first.
    for table in reversed(TABLES):
        op.drop_table(table)

    # c. Remove the enum value by rebuilding the type (Postgres cannot drop a label).
    #    The guard above made sure no row uses 'purchase'.
    op.execute("ALTER TYPE entitlement_source RENAME TO entitlement_source_old")
    op.execute("CREATE TYPE entitlement_source AS ENUM ('direct', 'bundle')")
    op.execute(
        "ALTER TABLE workspace_products ALTER COLUMN source TYPE entitlement_source "
        "USING source::text::entitlement_source"
    )
    op.execute("DROP TYPE entitlement_source_old")
