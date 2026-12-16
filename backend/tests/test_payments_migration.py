"""Revision paymig20261215: AV Suite's own subscription tables (roadmap row 4.2).

Everything here runs on throw-away databases built by Alembic:

- round trip up / down / up with existing workspace_products rows,
- the new 'purchase' entitlement source (database and model),
- the downgrade guard (any real money record stops the downgrade),
- every constraint of the 8 new tables, one accepted and one rejected row each,
- clinics with money records cannot be deleted,
- row level security is on, the models match the migration, and every new
  table that points to a clinic has its own clinic_id (demo reset).
"""

from __future__ import annotations

import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import asyncpg
import pytest
import pytest_asyncio
from alembic.autogenerate import compare_metadata
from alembic.config import Config as AlembicConfig
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import settings
from app.enums.product import EntitlementSource
from app.models import Base, WorkspaceProduct
from tests.conftest import assert_safe_test_database_url
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "paymig20261215"
PARENT = "elhide20261214"

# Parents first (the order of creation in upgrade).
TABLES = (
    "subscription_plans",
    "checkout_sessions",
    "subscriptions",
    "subscription_payments",
    "webhook_events",
    "subscription_invoices",
    "subscription_refunds",
    "subscription_document_counters",
)

LABELS_UP = ["direct", "bundle", "purchase"]
LABELS_DOWN = ["direct", "bundle"]


# --------------------------------------------------------------------------
# helpers


def _source() -> str:
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    assert_safe_test_database_url(source)
    return source


async def _labels(conn) -> list[str]:
    rows = await conn.fetch(
        "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
        "WHERE t.typname = 'entitlement_source' ORDER BY e.enumsortorder"
    )
    return [r[0] for r in rows]


async def _present_tables(conn) -> list[str]:
    rows = await conn.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY($1)",
        list(TABLES),
    )
    return sorted(r[0] for r in rows)


async def _workspace_rows(conn) -> list[str]:
    rows = await conn.fetch("SELECT to_jsonb(w)::text FROM workspace_products w ORDER BY product_id")
    return [r[0] for r in rows]


async def _state(dsn: str) -> dict:
    conn = await asyncpg.connect(dsn)
    try:
        tables = await _present_tables(conn)
        return {
            "version": await conn.fetchval("SELECT version_num FROM alembic_version"),
            "tables": tables,
            "labels": await _labels(conn),
            "old_type_left": await conn.fetchval(
                "SELECT count(*) FROM pg_type WHERE typname = 'entitlement_source_old'"
            ),
            "counts": {t: await conn.fetchval(f'SELECT count(*) FROM "{t}"') for t in tables},
            "workspace": await _workspace_rows(conn),
        }
    finally:
        await conn.close()


async def _clinic(conn) -> uuid.UUID:
    org, cid = uuid.uuid4(), uuid.uuid4()
    await _insert(conn, "organizations", {"id": org, "type": "clinic"})
    await _insert(
        conn,
        "clinics",
        {
            "id": cid,
            "name": f"Clinic {cid.hex[:6]}",
            "code": cid.hex[:6].upper(),
            "slug": f"c-{cid.hex[:10]}",
            "organization_id": org,
            "client_type": "clinic",
            "type": "clinic",
        },
    )
    return cid


async def _product(conn, product_id: str) -> None:
    await _insert(
        conn,
        "products",
        {"id": product_id, "slug": product_id, "allowed_clinic_types": ["clinic"]},
    )


async def _workspace_product(conn, clinic: uuid.UUID, product_id: str, source: str) -> None:
    await _insert(
        conn,
        "workspace_products",
        {"clinic_id": clinic, "product_id": product_id, "status": "enabled", "source": source},
    )


async def _plan(conn, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "slug": f"plan-{uuid.uuid4().hex[:10]}",
        "version": 1,
        "name": "Clinic Plan",
        "product_ids": ["crm"],
        "billing_period": "monthly",
        "price_paise": 100000,
        "gst_rate": Decimal("18.00"),
        "total_paise": 118000,
        "is_active": False,
    }
    row.update(over)
    await _insert(conn, "subscription_plans", row)
    return row["id"]


async def _checkout(conn, plan: uuid.UUID, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "kind": "new_clinic",
        "plan_id": plan,
        "amount_paise": 118000,
        "status": "created",
        "expires_at": datetime.now(timezone.utc) + timedelta(days=1),
    }
    row.update(over)
    await _insert(conn, "checkout_sessions", row)
    return row["id"]


async def _subscription(conn, clinic: uuid.UUID, plan: uuid.UUID, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "clinic_id": clinic,
        "plan_id": plan,
        "razorpay_subscription_id": f"sub_{uuid.uuid4().hex[:14]}",
        "status": "active",
    }
    row.update(over)
    await _insert(conn, "subscriptions", row)
    return row["id"]


async def _payment(conn, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "razorpay_payment_id": f"pay_{uuid.uuid4().hex[:14]}",
        "amount_paise": 118000,
        "status": "captured",
    }
    row.update(over)
    await _insert(conn, "subscription_payments", row)
    return row["id"]


async def _invoice(conn, clinic: uuid.UUID, payment: uuid.UUID, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "clinic_id": clinic,
        "payment_id": payment,
        "number": f"AV/{uuid.uuid4().hex[:12]}",
        "issued_at": datetime.now(timezone.utc),
        "buyer_name": "Demo Physio Clinic",
        "place_of_supply": "Delhi",
        "description": "AV Suite subscription",
        "taxable_paise": 100000,
        "gst_rate": Decimal("18.00"),
        "cgst_paise": 9000,
        "sgst_paise": 9000,
        "igst_paise": 0,
        "total_paise": 118000,
    }
    row.update(over)
    await _insert(conn, "subscription_invoices", row)
    return row["id"]


async def _refund(conn, clinic: uuid.UUID, payment: uuid.UUID, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "clinic_id": clinic,
        "payment_id": payment,
        "amount_paise": 50000,
        "status": "created",
        "reason": "Customer asked for a partial refund",
    }
    row.update(over)
    await _insert(conn, "subscription_refunds", row)
    return row["id"]


async def _webhook(conn, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "event_id": f"evt_{uuid.uuid4().hex[:16]}",
        "event_type": "payment.captured",
        "payload_sha256": "a" * 64,
    }
    row.update(over)
    await _insert(conn, "webhook_events", row)
    return row["id"]


async def _rejected(exc_type, constraint: str, awaitable) -> None:
    with pytest.raises(exc_type) as err:
        await awaitable
    assert err.value.constraint_name == constraint


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def paydb():
    """One database at head, shared by the tests that only add distinct rows."""
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        yield url, dsn
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 1. round trip


@pytest.mark.asyncio
async def test_round_trip_keeps_rows_enum_and_tables():
    script = ScriptDirectory.from_config(AlembicConfig(str(BACKEND_DIR / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT

    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            clinic = await _clinic(conn)
            await _product(conn, "pay-test-a")
            await _product(conn, "pay-test-b")
            await _workspace_product(conn, clinic, "pay-test-a", "direct")
            await _workspace_product(conn, clinic, "pay-test-b", "bundle")
            rows_before = await _workspace_rows(conn)
            assert len(rows_before) == 2
            assert await _labels(conn) == LABELS_DOWN
            assert await _present_tables(conn) == []
        finally:
            await conn.close()

        stages = (
            ("upgrade", REVISION, LABELS_UP, sorted(TABLES)),
            ("downgrade", PARENT, LABELS_DOWN, []),
            ("upgrade", REVISION, LABELS_UP, sorted(TABLES)),
        )
        for command, target, labels, tables in stages:
            _alembic(url, command, target)
            conn = await asyncpg.connect(dsn)
            try:
                assert await _workspace_rows(conn) == rows_before, command
                assert await _labels(conn) == labels, command
                assert await _present_tables(conn) == tables, command
                assert await conn.fetchval(
                    "SELECT count(*) FROM pg_type WHERE typname = 'entitlement_source_old'"
                ) == 0
                assert await conn.fetchval("SELECT version_num FROM alembic_version") == (
                    REVISION if command == "upgrade" else PARENT
                )
                # The column keeps its type name through the rebuild.
                assert await conn.fetchval(
                    "SELECT udt_name FROM information_schema.columns "
                    "WHERE table_name = 'workspace_products' AND column_name = 'source'"
                ) == "entitlement_source"
            finally:
                await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 2. 'purchase' source, database and model


@pytest.mark.asyncio
async def test_purchase_row_can_be_stored_and_read_by_the_model(paydb):
    url, dsn = paydb
    assert EntitlementSource.PURCHASE.value == "purchase"
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        product = f"pay-test-{uuid.uuid4().hex[:8]}"
        await _product(conn, product)
        await _workspace_product(conn, clinic, product, "purchase")
    finally:
        await conn.close()

    engine = create_async_engine(url)
    try:
        async with AsyncSession(engine) as session:
            row = (
                await session.execute(
                    select(WorkspaceProduct).where(WorkspaceProduct.product_id == product)
                )
            ).scalar_one()
            assert row.source is EntitlementSource.PURCHASE
    finally:
        await engine.dispose()


# --------------------------------------------------------------------------
# 3. downgrade guard


GUARD_CASES = {
    "subscriptions": "subscriptions",
    "subscription_payments": "subscription_payments",
    "subscription_invoices": "subscription_invoices",
    "subscription_refunds": "subscription_refunds",
    "purchase_entitlement": "workspace_products",
    "checkout_paid": "checkout_sessions",
    "checkout_provisioned": "checkout_sessions",
    "checkout_paid_not_provisioned": "checkout_sessions",
}


async def _seed_guard_case(conn, case: str) -> None:
    clinic = await _clinic(conn)
    plan = await _plan(conn)
    if case == "subscriptions":
        await _subscription(conn, clinic, plan)
    elif case in ("subscription_payments", "subscription_invoices", "subscription_refunds"):
        checkout = await _checkout(conn, plan)
        payment = await _payment(conn, clinic_id=clinic, checkout_session_id=checkout)
        if case == "subscription_invoices":
            await _invoice(conn, clinic, payment)
        if case == "subscription_refunds":
            await _refund(conn, clinic, payment)
    elif case == "purchase_entitlement":
        await _product(conn, "pay-test-p")
        await _workspace_product(conn, clinic, "pay-test-p", "purchase")
    else:
        status = case.removeprefix("checkout_")
        await _checkout(conn, plan, clinic_id=clinic, status=status)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", sorted(GUARD_CASES))
async def test_downgrade_is_refused_when_money_records_exist(case):
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", REVISION)
        conn = await asyncpg.connect(dsn)
        try:
            await _seed_guard_case(conn, case)
        finally:
            await conn.close()
        before = await _state(dsn)
        assert before["version"] == REVISION

        with pytest.raises(subprocess.CalledProcessError) as err:
            _alembic(url, "downgrade", PARENT)
        text = (err.value.stderr or "") + (err.value.stdout or "")
        assert "RuntimeError: paymig20261215 stopped:" in text
        assert GUARD_CASES[case] in text.split("paymig20261215 stopped:", 1)[1]

        # Nothing changed: revision, tables, enum and rows.
        assert await _state(dsn) == before
        assert before["labels"] == LABELS_UP
        assert before["tables"] == sorted(TABLES)
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 4. downgrade with only unpaid checkout and a plan


@pytest.mark.asyncio
async def test_downgrade_works_with_only_a_plan_and_an_unpaid_checkout():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        conn = await asyncpg.connect(dsn)
        try:
            plan = await _plan(conn, is_active=True)
            await _checkout(conn, plan, status="created")
            await _checkout(conn, plan, status="expired")
            await _checkout(conn, plan, status="failed")
        finally:
            await conn.close()

        _alembic(url, "downgrade", PARENT)
        state = await _state(dsn)
        assert state["version"] == PARENT
        assert state["tables"] == []
        assert state["labels"] == LABELS_DOWN
        assert state["old_type_left"] == 0
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 5. constraints, one accepted and one rejected row each


@pytest.mark.asyncio
async def test_duplicate_razorpay_payment_id_is_rejected(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        plan = await _plan(conn)
        checkout = await _checkout(conn, plan)
        same = f"pay_{uuid.uuid4().hex[:14]}"
        await _payment(conn, razorpay_payment_id=same, checkout_session_id=checkout)
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_subscription_payments_razorpay_payment_id",
            _payment(conn, razorpay_payment_id=same, checkout_session_id=checkout),
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_duplicate_provider_and_event_id_is_rejected(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        event = f"evt_{uuid.uuid4().hex[:16]}"
        await _webhook(conn, event_id=event)
        # The same event id from another provider is a different event.
        await _webhook(conn, event_id=event, provider="other")
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_webhook_events_provider_event_id",
            _webhook(conn, event_id=event),
        )
        row = await conn.fetchrow(
            "SELECT provider, attempts, received_at, processed_at FROM webhook_events "
            "WHERE event_id = $1 AND provider = 'razorpay'",
            event,
        )
        assert row["attempts"] == 0 and row["received_at"] is not None and row["processed_at"] is None
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_duplicate_invoice_number_and_second_invoice_for_a_payment_are_rejected(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        plan = await _plan(conn)
        checkout = await _checkout(conn, plan)
        pay1 = await _payment(conn, clinic_id=clinic, checkout_session_id=checkout)
        pay2 = await _payment(conn, clinic_id=clinic, checkout_session_id=checkout)
        number = f"AV/{uuid.uuid4().hex[:12]}"
        await _invoice(conn, clinic, pay1, number=number)
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_subscription_invoices_number",
            _invoice(conn, clinic, pay2, number=number),
        )
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_subscription_invoices_payment_id",
            _invoice(conn, clinic, pay1),
        )
        # A different number on a different payment is fine.
        await _invoice(conn, clinic, pay2)
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_one_open_checkout_per_clinic_until_it_expires(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        plan = await _plan(conn)
        first = await _checkout(conn, plan, kind="existing_clinic", clinic_id=clinic)
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_checkout_sessions_one_open_per_clinic",
            _checkout(conn, plan, kind="existing_clinic", clinic_id=clinic),
        )
        await conn.execute("UPDATE checkout_sessions SET status = 'expired' WHERE id = $1", first)
        second = await _checkout(conn, plan, kind="existing_clinic", clinic_id=clinic)
        # Closed rows may pile up; only the open one is limited.
        await conn.execute("UPDATE checkout_sessions SET status = 'failed' WHERE id = $1", second)
        await _checkout(conn, plan, kind="existing_clinic", clinic_id=clinic)
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_two_open_new_clinic_checkouts_may_share_an_email(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        plan = await _plan(conn)
        email = f"owner-{uuid.uuid4().hex[:6]}@example.in"
        await _checkout(conn, plan, owner_email=email)
        await _checkout(conn, plan, owner_email=email)
        await _checkout(conn, plan, owner_email=email.upper())
        count = await conn.fetchval(
            "SELECT count(*) FROM checkout_sessions WHERE lower(owner_email) = $1 AND status = 'created'",
            email,
        )
        assert count == 3
        # The index is on lower(owner_email) and is not unique.
        indexdef = await conn.fetchval(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_checkout_sessions_owner_email_lower'"
        )
        assert "lower((owner_email)::text)" in indexdef
        assert "UNIQUE" not in indexdef
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_only_one_active_version_per_plan_slug(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        slug = f"pro-{uuid.uuid4().hex[:8]}"
        await _plan(conn, slug=slug, version=1, is_active=True)
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_subscription_plans_one_active_per_slug",
            _plan(conn, slug=slug, version=2, is_active=True),
        )
        await _plan(conn, slug=slug, version=2, is_active=False)
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_subscription_plans_slug_version",
            _plan(conn, slug=slug, version=2, is_active=False),
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_plan_without_products_is_rejected(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        await _plan(conn, product_ids=["crm", "posture"])
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_subscription_plans_product_ids_not_empty",
            _plan(conn, product_ids=[]),
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "constraint, bad",
    [
        ("ck_subscription_plans_billing_period", {"billing_period": "weekly"}),
        ("ck_subscription_plans_billing_interval_min", {"billing_interval": 0}),
        ("ck_subscription_plans_version_min", {"version": 0}),
        ("ck_subscription_plans_price_positive", {"price_paise": 0}),
        ("ck_subscription_plans_total_ge_price", {"price_paise": 100000, "total_paise": 99999}),
        ("ck_subscription_plans_gst_rate_range", {"gst_rate": Decimal("100.01")}),
    ],
)
async def test_plan_checks(paydb, constraint, bad):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        await _plan(conn, billing_period="yearly", billing_interval=1, gst_rate=Decimal("100.00"))
        await _rejected(asyncpg.CheckViolationError, constraint, _plan(conn, **bad))
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_provisioned_checkout_cannot_keep_a_password_hash(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        plan = await _plan(conn)
        await _checkout(conn, plan, status="created", password_hash="$2b$12$stored-until-provisioned")
        await _checkout(conn, plan, status="provisioned", password_hash=None)
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_checkout_sessions_provisioned_no_password",
            _checkout(conn, plan, status="provisioned", password_hash="$2b$12$still-here"),
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_checkout_own_status_kind_and_amount_checks(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        plan = await _plan(conn)
        clinic = await _clinic(conn)
        for status in ("created", "paid", "provisioned", "paid_not_provisioned", "failed", "expired"):
            await _checkout(conn, plan, status=status)
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_checkout_sessions_status",
            _checkout(conn, plan, status="captured"),
        )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_checkout_sessions_kind",
            _checkout(conn, plan, kind="renewal"),
        )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_checkout_sessions_amount_positive",
            _checkout(conn, plan, amount_paise=0),
        )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_checkout_sessions_existing_clinic_needs_clinic",
            _checkout(conn, plan, kind="existing_clinic", clinic_id=None),
        )
        await _checkout(conn, plan, kind="existing_clinic", clinic_id=clinic, status="expired")
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_payment_needs_a_subscription_or_a_checkout(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        plan = await _plan(conn)
        checkout = await _checkout(conn, plan)
        subscription = await _subscription(conn, clinic, plan)
        # Money may arrive before the clinic exists.
        await _payment(conn, checkout_session_id=checkout, clinic_id=None, subscription_id=None)
        await _payment(conn, subscription_id=subscription, clinic_id=clinic)
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_subscription_payments_has_parent",
            _payment(conn, clinic_id=clinic, subscription_id=None, checkout_session_id=None),
        )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_subscription_payments_amount_positive",
            _payment(conn, checkout_session_id=checkout, amount_paise=0),
        )
        # Razorpay's own status values are never refused.
        await _payment(conn, checkout_session_id=checkout, status="future_status")
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_invoice_amounts_must_add_up(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        plan = await _plan(conn)
        checkout = await _checkout(conn, plan)
        payments = [await _payment(conn, clinic_id=clinic, checkout_session_id=checkout) for _ in range(5)]
        # Intra-state: CGST + SGST.
        await _invoice(conn, clinic, payments[0])
        # Inter-state: IGST alone.
        await _invoice(
            conn, clinic, payments[1], cgst_paise=0, sgst_paise=0, igst_paise=18000, total_paise=118000
        )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_subscription_invoices_total_matches",
            _invoice(conn, clinic, payments[2], total_paise=118001),
        )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_subscription_invoices_one_tax_kind",
            _invoice(conn, clinic, payments[3], cgst_paise=9000, sgst_paise=0, igst_paise=9000),
        )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_subscription_invoices_amounts_non_negative",
            _invoice(conn, clinic, payments[4], taxable_paise=-1, cgst_paise=0, sgst_paise=0,
                     igst_paise=0, total_paise=-1),
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_refunds_are_partial_and_positive(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        plan = await _plan(conn)
        checkout = await _checkout(conn, plan)
        payment = await _payment(conn, clinic_id=clinic, checkout_session_id=checkout)
        await _refund(conn, clinic, payment, amount_paise=30000)
        await _refund(conn, clinic, payment, amount_paise=20000)
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_subscription_refunds_amount_positive",
            _refund(conn, clinic, payment, amount_paise=0),
        )
        number = f"CN/{uuid.uuid4().hex[:10]}"
        await _refund(conn, clinic, payment, credit_note_number=number)
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_subscription_refunds_credit_note_number",
            _refund(conn, clinic, payment, credit_note_number=number),
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_document_counter_key_is_doc_type_and_period(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            "INSERT INTO subscription_document_counters (doc_type, period) VALUES ('INV', '2627')"
        )
        await conn.execute(
            "INSERT INTO subscription_document_counters (doc_type, period) VALUES ('CN', '2627')"
        )
        assert await conn.fetchval(
            "SELECT last_number FROM subscription_document_counters WHERE doc_type = 'INV'"
        ) == 0
        await _rejected(
            asyncpg.UniqueViolationError,
            "pk_subscription_document_counters",
            conn.execute(
                "INSERT INTO subscription_document_counters (doc_type, period) VALUES ('INV', '2627')"
            ),
        )
        cols = {
            r[0]
            for r in await conn.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'subscription_document_counters'"
            )
        }
        assert cols == {"doc_type", "period", "last_number"}
    finally:
        await conn.close()


# --------------------------------------------------------------------------
# 6. clinics with money records cannot be deleted


@pytest.mark.asyncio
async def test_clinic_with_a_subscription_payment_cannot_be_deleted(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        plan = await _plan(conn)
        checkout = await _checkout(conn, plan)
        paid = await _clinic(conn)
        await _payment(conn, clinic_id=paid, checkout_session_id=checkout)
        free = await _clinic(conn)

        await _rejected(
            asyncpg.ForeignKeyViolationError,
            "fk_subscription_payments_clinic_id",
            conn.execute("DELETE FROM clinics WHERE id = $1", paid),
        )
        assert await conn.fetchval("SELECT count(*) FROM clinics WHERE id = $1", paid) == 1
        # A clinic with no money record is deleted as before.
        await conn.execute("DELETE FROM clinics WHERE id = $1", free)
        assert await conn.fetchval("SELECT count(*) FROM clinics WHERE id = $1", free) == 0
    finally:
        await conn.close()


# --------------------------------------------------------------------------
# 7. row level security


@pytest.mark.asyncio
async def test_row_level_security_is_on_without_policies_or_force(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE relkind = 'r' AND relname = ANY($1)",
            list(TABLES),
        )
        assert sorted(r["relname"] for r in rows) == sorted(TABLES)
        assert all(r["relrowsecurity"] for r in rows)
        assert not any(r["relforcerowsecurity"] for r in rows)
        assert await conn.fetchval(
            "SELECT count(*) FROM pg_policies WHERE tablename = ANY($1)", list(TABLES)
        ) == 0
    finally:
        await conn.close()


# --------------------------------------------------------------------------
# 8. models = migration


def _flatten(diffs):
    for item in diffs:
        if isinstance(item, list):
            yield from _flatten(item)
        else:
            yield item


def _model_vs_database(sync_conn):
    def include_name(name, type_, parent_names):
        return name in TABLES if type_ == "table" else True

    def include_object(obj, name, type_, reflected, compare_to):
        if type_ == "table":
            return name in TABLES
        table = getattr(obj, "table", None)
        return table is None or table.name in TABLES

    context = MigrationContext.configure(
        sync_conn,
        opts={
            "compare_type": True,
            "compare_server_default": True,
            "include_name": include_name,
            "include_object": include_object,
        },
    )
    return [repr(d) for d in _flatten(compare_metadata(context, Base.metadata))]


@pytest.mark.asyncio
async def test_models_match_the_migrated_database():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        engine = create_async_engine(url)
        try:
            async with engine.connect() as conn:
                assert await conn.run_sync(_model_vs_database) == []

            # Control: the comparison does see a difference when there is one.
            raw = await asyncpg.connect(dsn)
            try:
                await raw.execute("ALTER TABLE subscription_refunds ALTER COLUMN reason DROP NOT NULL")
                await raw.execute("DROP INDEX ix_subscriptions_current_end")
            finally:
                await raw.close()
            async with engine.connect() as conn:
                diffs = await conn.run_sync(_model_vs_database)
            assert any("reason" in d for d in diffs)
            assert any("ix_subscriptions_current_end" in d for d in diffs)
        finally:
            await engine.dispose()
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 9. demo reset: every new table that points to a clinic has clinic_id


@pytest.mark.asyncio
async def test_tables_pointing_to_a_clinic_have_their_own_clinic_id(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        pointing = {
            r[0]
            for r in await conn.fetch(
                """SELECT DISTINCT c.conrelid::regclass::text
                   FROM pg_constraint c
                   WHERE c.contype = 'f'
                     AND c.conrelid::regclass::text = ANY($1)
                     AND c.confrelid::regclass::text = ANY($2)""",
                list(TABLES),
                ["clinics", "subscriptions", "subscription_payments", "checkout_sessions"],
            )
        }
        # Guard against a vacuous check.
        assert pointing == {
            "checkout_sessions",
            "subscriptions",
            "subscription_payments",
            "subscription_invoices",
            "subscription_refunds",
        }
        have = {
            r[0]
            for r in await conn.fetch(
                "SELECT table_name FROM information_schema.columns "
                "WHERE column_name = 'clinic_id' AND table_name = ANY($1)",
                list(TABLES),
            )
        }
        assert pointing <= have
    finally:
        await conn.close()


# --------------------------------------------------------------------------
# Rules of the prompt that are cheap to keep checking


@pytest.mark.asyncio
async def test_foreign_key_delete_rules_and_foreign_key_indexes(paydb):
    _, dsn = paydb
    conn = await asyncpg.connect(dsn)
    try:
        fks = await conn.fetch(
            """SELECT c.conname, c.conrelid::regclass::text AS tbl, c.confrelid::regclass::text AS ref,
                      c.confdeltype::text AS ondelete, a.attname AS col, a.attnum AS attnum, c.conrelid AS relid
               FROM pg_constraint c
               JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
               WHERE c.contype = 'f' AND c.conrelid::regclass::text = ANY($1)""",
            list(TABLES),
        )
        assert len(fks) == 13
        for fk in fks:
            if fk["ref"] in ("users", "platform_operators"):
                assert fk["ondelete"] == "n", fk["conname"]  # SET NULL
            else:
                assert fk["ondelete"] == "a", fk["conname"]  # NO ACTION: money never cascades
            assert fk["ref"] != "payments"  # the CRM patient payments table
            # Each foreign key column leads a plain (non partial, non expression) index.
            leading = await conn.fetchval(
                "SELECT count(*) FROM pg_index i WHERE i.indrelid = $1 AND i.indkey[0] = $2 "
                "AND i.indpred IS NULL",
                fk["relid"],
                fk["attnum"],
            )
            assert leading >= 1, f"{fk['tbl']}.{fk['col']} has no plain index"
    finally:
        await conn.close()
