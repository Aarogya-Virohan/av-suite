"""Revision mktstore20261223: public marketplace tables (roadmap row 1.12).

Everything here runs on throw-away databases built by Alembic:

- up / down / up with existing users, clinics and products rows,
- every CHECK and UNIQUE of the 10 tables, one accepted and one rejected row,
- the downgrade guard (paid records stop it, unpaid ones do not),
- row level security, foreign key indexes, models match the migration,
- the staging demo reset still works with an order and its items present.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import asyncpg
import pytest
import pytest_asyncio
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.models import Base
from tests.conftest import assert_safe_test_database_url
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "mktstore20261223"
PARENT = "owneracc20261220"

TABLES = (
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

NOW = datetime.now(timezone.utc)


def _source() -> str:
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    assert_safe_test_database_url(source)
    return source


def _u() -> str:
    return uuid.uuid4().hex[:12]


async def _row(conn, table: str, base: dict, over: dict):
    row = {**base, **over}
    if table != "login_invites":
        row.setdefault("id", uuid.uuid4())
    await _insert(conn, table, row)
    return row.get("id")


async def _clinic(conn, slug: str | None = None) -> uuid.UUID:
    org, cid = uuid.uuid4(), uuid.uuid4()
    await _insert(conn, "organizations", {"id": org, "type": "clinic"})
    await _insert(
        conn,
        "clinics",
        {
            "id": cid,
            "name": "Clinic",
            "code": _u()[:6].upper(),
            "slug": slug or f"c-{_u()}",
            "organization_id": org,
            "client_type": "clinic",
            "type": "clinic",
        },
    )
    return cid


async def _user(conn, email: str | None = None) -> uuid.UUID:
    uid = uuid.uuid4()
    await _insert(conn, "users", {"id": uid, "email": email or f"{_u()}@example.in"})
    return uid


async def _product(conn) -> str:
    pid = f"mkt-{_u()}"
    await _insert(conn, "products", {"id": pid, "slug": pid, "allowed_clinic_types": ["clinic"]})
    return pid


async def _tool(conn, **over):
    base = {"slug": f"t-{_u()}", "name": "Tool", "tool_group": "clinical", "summary": "s"}
    return await _row(conn, "store_tool_pages", base, over)


async def _category(conn, **over):
    return await _row(conn, "store_categories", {"name": "C", "slug": f"c-{_u()}"}, over)


async def _brand(conn, **over):
    return await _row(conn, "store_brands", {"name": "B", "slug": f"b-{_u()}"}, over)


async def _item_for_sale(conn, **over):
    if "category_id" not in over:
        over["category_id"] = await _category(conn)
    return await _row(conn, "store_products", {"slug": f"p-{_u()}", "name": "P"}, over)


async def _post(conn, **over):
    base = {"kind": "article", "slug": f"a-{_u()}", "title": "T", "summary": "s", "topic": "x"}
    return await _row(conn, "content_posts", base, over)


async def _site_item(conn, **over):
    return await _row(conn, "store_site_items", {"kind": "banner", "title": "T"}, over)


async def _signup(conn, **over):
    base = {"email": f"{_u()}@example.in", "consent_at": NOW, "unsubscribe_token": _u()}
    return await _row(conn, "newsletter_signups", base, over)


async def _order(conn, **over):
    base = {
        "order_number": f"AV-{_u()}",
        "buyer_name": "Buyer",
        "buyer_email": "buyer@example.in",
        "buyer_phone": "+919000000001",
        "address_line": "1 Road",
        "city": "Delhi",
        "state": "Delhi",
        "pincode": "110001",
        "taxable_paise": 10000,
        "gst_paise": 1800,
        "total_paise": 11800,
    }
    return await _row(conn, "store_orders", base, over)


async def _order_item(conn, **over):
    if "order_id" not in over:
        over["order_id"] = await _order(conn)
    base = {
        "product_name": "P",
        "product_slug": "p",
        "quantity": 1,
        "unit_price_paise": 10000,
        "gst_rate": Decimal("18.00"),
        "line_total_paise": 11800,
    }
    return await _row(conn, "store_order_items", base, over)


async def _invite(conn, **over):
    if "user_id" not in over:
        over["user_id"] = await _user(conn)
    return await _row(conn, "login_invites", {"expires_at": NOW + timedelta(hours=72)}, over)


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def mktdb():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        yield url, dsn
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 1. round trip, existing data untouched


async def _existing(conn) -> dict:
    out = {}
    for table in ("users", "clinics", "products"):
        rows = await conn.fetch(f"SELECT to_jsonb(t)::text FROM {table} t ORDER BY t.id::text")
        out[table] = [r[0] for r in rows]
    out["user_columns"] = [
        tuple(r)
        for r in await conn.fetch(
            "SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = 'users' ORDER BY ordinal_position"
        )
    ]
    return out


async def _present(conn) -> list[str]:
    rows = await conn.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY($1)", list(TABLES)
    )
    return sorted(r[0] for r in rows)


@pytest.mark.asyncio
async def test_round_trip_leaves_existing_tables_alone():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            await _clinic(conn)
            await _user(conn)
            await _product(conn)
            before = await _existing(conn)
            assert before["users"] and before["clinics"] and before["products"]
        finally:
            await conn.close()

        for command, target, tables in (
            ("upgrade", REVISION, sorted(TABLES)),
            ("downgrade", PARENT, []),
            ("upgrade", REVISION, sorted(TABLES)),
        ):
            _alembic(url, command, target)
            conn = await asyncpg.connect(dsn)
            try:
                assert await _existing(conn) == before, command
                assert await _present(conn) == tables, command
                assert await conn.fetchval("SELECT version_num FROM alembic_version") == target
                for table in tables:
                    assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0
            finally:
                await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 2. every CHECK and UNIQUE


PRICE = {"price_paise": 10000, "gst_rate": Decimal("18.00"), "total_paise": 11800}

# constraint -> (builder, accepted row, rejected row)
CHECKS = {
    "ck_store_tool_pages_tool_group": (_tool, {"tool_group": "management"}, {"tool_group": "other"}),
    "ck_store_tool_pages_state": (_tool, {"state": "hidden"}, {"state": "off"}),
    "ck_store_tool_pages_live_needs_product": (_tool, {"state": "coming_soon"}, {"state": "live"}),
    "ck_store_products_stock_state": (_item_for_sale, {"stock_state": "made_to_order"}, {"stock_state": "gone"}),
    "ck_store_products_price_all_or_none": (_item_for_sale, PRICE, {"price_paise": 10000}),
    "ck_store_products_price_positive": (_item_for_sale, PRICE, {**PRICE, "price_paise": 0}),
    "ck_store_products_total_ge_price": (_item_for_sale, PRICE, {**PRICE, "total_paise": 9999}),
    "ck_store_products_gst_rate_range": (_item_for_sale, PRICE, {**PRICE, "gst_rate": Decimal("100.01")}),
    "ck_content_posts_kind": (_post, {"kind": "newsletter"}, {"kind": "video"}),
    "ck_content_posts_status": (_post, {"status": "draft"}, {"status": "hidden"}),
    "ck_content_posts_read_minutes_min": (_post, {"read_minutes": 1}, {"read_minutes": 0}),
    "ck_content_posts_published_needs_time": (
        _post,
        {"status": "published", "published_at": NOW},
        {"status": "published"},
    ),
    "ck_store_site_items_kind": (_site_item, {"kind": "website"}, {"kind": "popup"}),
    "ck_store_site_items_ends_after_starts": (
        _site_item,
        {"starts_at": NOW, "ends_at": NOW + timedelta(days=1)},
        {"starts_at": NOW, "ends_at": NOW},
    ),
    "ck_newsletter_signups_email_lower": (
        _signup,
        {"email": "low@example.in"},
        {"email": "Up@example.in"},
    ),
    "ck_store_orders_status": (_order, {"status": "expired"}, {"status": "done"}),
    "ck_store_orders_fulfilment_status": (
        _order,
        {"fulfilment_status": "packed"},
        {"fulfilment_status": "lost"},
    ),
    "ck_store_orders_total_matches": (_order, {}, {"total_paise": 11801}),
    "ck_store_orders_amounts_non_negative": (
        _order,
        {"shipping_paise": 100, "total_paise": 11900},
        {"taxable_paise": -1, "gst_paise": 101, "total_paise": 100},
    ),
    "ck_store_orders_total_positive": (
        _order,
        {},
        {"taxable_paise": 0, "gst_paise": 0, "total_paise": 0},
    ),
    "ck_store_orders_refunded_range": (_order, {"refunded_paise": 11800}, {"refunded_paise": 11801}),
    "ck_store_orders_paid_needs_payment": (
        _order,
        {"status": "paid", "razorpay_payment_id": "pay_check"},
        {"status": "paid"},
    ),
    "ck_store_order_items_quantity_min": (_order_item, {"quantity": 1}, {"quantity": 0}),
    "ck_store_order_items_amounts_non_negative": (
        _order_item,
        {"unit_price_paise": 0, "line_total_paise": 0},
        {"line_total_paise": -1},
    ),
}

# constraint -> (builder, column that must not repeat)
UNIQUES = {
    "uq_store_tool_pages_slug": (_tool, "slug"),
    "uq_store_tool_pages_product_key": (_tool, "product_key"),
    "uq_store_categories_slug": (_category, "slug"),
    "uq_store_brands_slug": (_brand, "slug"),
    "uq_store_products_slug": (_item_for_sale, "slug"),
    "uq_content_posts_slug": (_post, "slug"),
    "uq_newsletter_signups_email": (_signup, "email"),
    "uq_newsletter_signups_unsubscribe_token": (_signup, "unsubscribe_token"),
    "uq_store_orders_order_number": (_order, "order_number"),
    "uq_store_orders_razorpay_order_id": (_order, "razorpay_order_id"),
    "uq_store_orders_razorpay_payment_id": (_order, "razorpay_payment_id"),
    "pk_login_invites": (_invite, "user_id"),
}


@pytest.mark.asyncio
async def test_the_case_lists_cover_every_check_and_unique(mktdb):
    _, dsn = mktdb
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT conname FROM pg_constraint WHERE contype IN ('c', 'u') "
            "AND conrelid::regclass::text = ANY($1)",
            list(TABLES),
        )
        assert {r[0] for r in rows} == set(CHECKS) | (set(UNIQUES) - {"pk_login_invites"})
    finally:
        await conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("constraint", sorted(CHECKS))
async def test_check(mktdb, constraint):
    _, dsn = mktdb
    build, good, bad = CHECKS[constraint]
    conn = await asyncpg.connect(dsn)
    try:
        await build(conn, **dict(good))
        with pytest.raises(asyncpg.CheckViolationError) as err:
            await build(conn, **dict(bad))
        assert err.value.constraint_name == constraint
    finally:
        await conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("constraint", sorted(UNIQUES))
async def test_unique(mktdb, constraint):
    _, dsn = mktdb
    build, column = UNIQUES[constraint]
    conn = await asyncpg.connect(dsn)
    try:
        if column == "product_key":
            value = await _product(conn)
        elif column == "user_id":
            value = await _user(conn)
        else:
            value = f"u-{_u()}"
        await build(conn, **{column: value})
        with pytest.raises(asyncpg.UniqueViolationError) as err:
            await build(conn, **{column: value})
        assert err.value.constraint_name == constraint
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_defaults_and_delete_rules(mktdb):
    _, dsn = mktdb
    conn = await asyncpg.connect(dsn)
    try:
        product = await _item_for_sale(conn)
        row = await conn.fetchrow("SELECT * FROM store_products WHERE id = $1", product)
        assert (row["currency"], row["stock_state"], row["is_published"], row["images"], row["specs"]) == (
            "INR", "in_stock", False, "[]", "[]",
        )
        user = await _user(conn)
        order = await _order(conn, created_by_user_id=user)
        item = await _order_item(conn, order_id=order, product_id=product)
        await _invite(conn, user_id=user)

        await conn.execute("DELETE FROM store_products WHERE id = $1", product)
        assert await conn.fetchval("SELECT product_id FROM store_order_items WHERE id = $1", item) is None
        await conn.execute("DELETE FROM users WHERE id = $1", user)
        assert await conn.fetchval("SELECT created_by_user_id FROM store_orders WHERE id = $1", order) is None
        assert await conn.fetchval("SELECT count(*) FROM login_invites WHERE user_id = $1", user) == 0
        await conn.execute("DELETE FROM store_orders WHERE id = $1", order)
        assert await conn.fetchval("SELECT count(*) FROM store_order_items WHERE id = $1", item) == 0
    finally:
        await conn.close()


# --------------------------------------------------------------------------
# 3. downgrade guard


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "order",
    [
        {"status": "paid", "razorpay_payment_id": "pay_1"},
        {"status": "refunded", "razorpay_payment_id": "pay_1"},
        {"status": "cancelled", "razorpay_payment_id": "pay_1"},
    ],
    ids=["paid", "refunded", "payment_id_only"],
)
async def test_downgrade_is_refused_when_a_paid_order_exists(order):
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", REVISION)
        conn = await asyncpg.connect(dsn)
        try:
            await _order_item(conn, order_id=await _order(conn, **order))
        finally:
            await conn.close()

        with pytest.raises(subprocess.CalledProcessError) as err:
            _alembic(url, "downgrade", PARENT)
        assert "mktstore20261223 stopped:" in err.value.stderr

        conn = await asyncpg.connect(dsn)
        try:
            assert await conn.fetchval("SELECT version_num FROM alembic_version") == REVISION
            assert await _present(conn) == sorted(TABLES)
            assert await conn.fetchval("SELECT count(*) FROM store_order_items") == 1
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


@pytest.mark.asyncio
async def test_downgrade_works_with_only_unpaid_orders():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        conn = await asyncpg.connect(dsn)
        try:
            for status in ("created", "failed", "expired", "cancelled"):
                await _order_item(conn, order_id=await _order(conn, status=status))
        finally:
            await conn.close()
        _alembic(url, "downgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            assert await _present(conn) == []
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 4. row level security, foreign key indexes


@pytest.mark.asyncio
async def test_row_level_security_is_on_without_policies_or_force(mktdb):
    _, dsn = mktdb
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE relkind = 'r' AND relname = ANY($1)",
            list(TABLES),
        )
        assert sorted(r["relname"] for r in rows) == sorted(TABLES)
        assert all(r["relrowsecurity"] and not r["relforcerowsecurity"] for r in rows)
        assert await conn.fetchval(
            "SELECT count(*) FROM pg_policies WHERE tablename = ANY($1)", list(TABLES)
        ) == 0
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_every_foreign_key_has_an_index(mktdb):
    _, dsn = mktdb
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            """SELECT c.conname, EXISTS (
                   SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid
                   AND i.indkey[0] = c.conkey[1] AND i.indpred IS NULL) AS indexed
               FROM pg_constraint c
               WHERE c.contype = 'f' AND c.conrelid::regclass::text = ANY($1)""",
            list(TABLES),
        )
        assert len(rows) == 9
        assert [r["conname"] for r in rows if not r["indexed"]] == []
    finally:
        await conn.close()


# --------------------------------------------------------------------------
# 5. models = migration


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


def _checks_from_models() -> set[str]:
    return {
        c.name
        for t in TABLES
        for c in Base.metadata.tables[t].constraints
        if type(c).__name__ in ("CheckConstraint", "UniqueConstraint")
    }


@pytest.mark.asyncio
async def test_models_match_the_migrated_database():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        engine = create_async_engine(url)
        try:
            async with engine.connect() as conn:
                assert await conn.run_sync(_model_vs_database) == []
            # compare_metadata does not look at CHECKs, so compare their names.
            assert _checks_from_models() == set(CHECKS) | (set(UNIQUES) - {"pk_login_invites"})

            # Control: the comparison does see a difference when there is one.
            raw = await asyncpg.connect(dsn)
            try:
                await raw.execute("ALTER TABLE store_orders ALTER COLUMN city DROP NOT NULL")
                await raw.execute("DROP INDEX ix_store_products_brand_id")
            finally:
                await raw.close()
            async with engine.connect() as conn:
                diffs = await conn.run_sync(_model_vs_database)
            assert any("city" in d for d in diffs)
            assert any("ix_store_products_brand_id" in d for d in diffs)
        finally:
            await engine.dispose()
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 6. staging demo reset (tests/seed.py) with store rows present


@pytest.mark.asyncio
async def test_demo_reset_works_with_an_order_and_its_items():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        conn = await asyncpg.connect(dsn)
        try:
            clinic = await _clinic(conn, slug="av-demo-physio")
            user = await _user(conn, email="admin@physiodemo.in")
            product = await _item_for_sale(conn)
            order = await _order(
                conn, clinic_id=clinic, created_by_user_id=user,
                status="paid", razorpay_payment_id="pay_demo",
            )
            await _order_item(conn, order_id=order, product_id=product)
            await _invite(conn, user_id=user)
            other = await _order(conn, clinic_id=await _clinic(conn))
            await _order_item(conn, order_id=other)
        finally:
            await conn.close()

        env = {**os.environ, "DEBUG": "false", "DATABASE_URL": url}
        env.pop("TEST_DATABASE_URL", None)
        subprocess.run(
            [sys.executable, "-c", "import asyncio; from tests.seed import reset_demo; asyncio.run(reset_demo())"],
            cwd=BACKEND_DIR, env=env, check=True, capture_output=True, text=True,
        )

        conn = await asyncpg.connect(dsn)
        try:
            assert await conn.fetchval("SELECT count(*) FROM clinics WHERE id = $1", clinic) == 0
            assert await conn.fetchval("SELECT count(*) FROM users WHERE id = $1", user) == 0
            assert [r[0] for r in await conn.fetch("SELECT id FROM store_orders")] == [other]
            assert await conn.fetchval("SELECT count(*) FROM store_order_items") == 1
            assert await conn.fetchval("SELECT count(*) FROM login_invites") == 0
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)
