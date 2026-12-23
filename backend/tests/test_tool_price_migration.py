"""Revision toolprice20261223: tool prices, plan origin, price breakdown.

On throw-away databases built by Alembic: up / down / up with rows present,
cart plans switched off (never deleted) by the downgrade, the constraints, row
level security, and models = migration.
"""

from __future__ import annotations

import json

import asyncpg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.ext.asyncio import create_async_engine

from app.models import Base
from app.models.subscription import SubscriptionPlan, SubscriptionToolPrice
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_payments_migration import _checkout, _plan, _source
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "toolprice20261223"
PARENT = "mktstore20261223"
TABLE = "subscription_tool_prices"
CART_SLUG = "cart-" + "0a1b2c3d4e" * 4


async def _price(conn, **over):
    await _insert(conn, TABLE, {
        "tool_key": "crm", "billing_period": "monthly", "price_paise": 100000, "gst_rate": 18,
        "version": 1, "is_active": True, **over})


async def _plans(conn, columns="slug, is_active"):
    rows = await conn.fetch(f"SELECT {columns} FROM subscription_plans ORDER BY slug")
    return [tuple(r) for r in rows]


@pytest.mark.asyncio
async def test_up_down_up_with_rows():
    script = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            by_hand = await _plan(conn, slug="by-hand", is_active=True, razorpay_plan_id="plan_h")
            old = await _checkout(conn, by_hand)

            _alembic(url, "upgrade", REVISION)
            assert await _plans(conn, "slug, origin, is_active") == [
                ("by-hand", "hand_loaded", True)]
            assert await conn.fetchval(
                "SELECT price_breakdown FROM checkout_sessions WHERE id = $1", old) is None
            # A plan written without an origin, as the older loader does, is hand-loaded.
            await _plan(conn, slug="cart-by-hand", is_active=True)
            made = await _plan(conn, slug=CART_SLUG, is_active=True, origin="cart",
                               razorpay_plan_id="plan_c")
            await _checkout(conn, made, price_breakdown=json.dumps({"total_paise": 118000}))
            await _price(conn)

            _alembic(url, "downgrade", PARENT)
            assert await _plans(conn) == [
                ("by-hand", True), (CART_SLUG, False), ("cart-by-hand", True)]
            assert await conn.fetchval("SELECT count(*) FROM checkout_sessions") == 2
            assert await conn.fetchval("SELECT to_regclass($1)", TABLE) is None

            _alembic(url, "upgrade", REVISION)
            assert await _plans(conn, "slug, origin, is_active") == [
                ("by-hand", "hand_loaded", True), (CART_SLUG, "cart", False),
                ("cart-by-hand", "hand_loaded", True)]
            assert await conn.fetchval(f"SELECT count(*) FROM {TABLE}") == 0
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


@pytest.mark.asyncio
async def test_constraints_rls_and_models():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", REVISION)
        conn = await asyncpg.connect(dsn)
        try:
            await _price(conn)
            await _price(conn, version=2, is_active=False)
            await _price(conn, billing_period="yearly")
            for bad, constraint in (
                ({"version": 3}, "uq_subscription_tool_prices_one_active"),
                ({"version": 2, "is_active": False}, "uq_subscription_tool_prices_version"),
                ({"tool_key": "x", "price_paise": 100050}, "ck_subscription_tool_prices_whole_rupees"),
                ({"tool_key": "x", "price_paise": 0}, "ck_subscription_tool_prices_whole_rupees"),
                ({"tool_key": "x", "gst_rate": 101}, "ck_subscription_tool_prices_gst_rate_range"),
                ({"tool_key": "x", "version": 0}, "ck_subscription_tool_prices_version_min"),
                ({"tool_key": "x", "billing_period": "weekly"},
                 "ck_subscription_tool_prices_billing_period"),
            ):
                with pytest.raises(asyncpg.IntegrityConstraintViolationError) as err:
                    await _price(conn, **bad)
                assert err.value.constraint_name == constraint
            with pytest.raises(asyncpg.CheckViolationError) as err:
                await _plan(conn, origin="other")
            assert err.value.constraint_name == "ck_subscription_plans_origin"

            row = await conn.fetchrow(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = $1", TABLE)
            assert tuple(row) == (True, False)
            assert await conn.fetchval(
                "SELECT count(*) FROM pg_policies WHERE tablename = $1", TABLE) == 0
            checks = {r[0] for r in await conn.fetch(
                "SELECT conname FROM pg_constraint WHERE contype = 'c'"
                " AND conrelid IN ($1::regclass, 'subscription_plans'::regclass)", TABLE)}
        finally:
            await conn.close()
        assert checks == {
            c.name for model in (SubscriptionToolPrice, SubscriptionPlan)
            for c in model.__table__.constraints if str(c.name).startswith("ck_")}

        def differences(sync_conn):
            context = MigrationContext.configure(sync_conn, opts={
                "compare_type": True, "compare_server_default": True,
                "include_object": lambda obj, name, type_, *_: (
                    name if type_ == "table" else obj.table.name
                ) in (TABLE, "subscription_plans", "checkout_sessions")})
            return compare_metadata(context, Base.metadata)

        engine = create_async_engine(url)
        try:
            async with engine.connect() as db:
                assert await db.run_sync(differences) == []
        finally:
            await engine.dispose()
    finally:
        await _drop_db(admin_dsn, name)
