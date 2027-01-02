"""Revision mfaprep20261216 (lane AUTH-a): database foundation for two-step login
and forgot password. Columns and tables only; nothing uses them yet.

Everything here runs on throw-away databases built by Alembic:

- round trip up / down / up with existing users and clinics (old rows keep their
  values, get the defaults, and come back intact after the downgrade),
- every constraint, one accepted and one rejected row each,
- cascade on user delete,
- row level security is on, without policies and without FORCE,
- the models match the migration,
- the demo reset (tests/seed.py reset_demo) still works with rows in the new tables,
- no mfa / recovery / reset column is part of any API answer.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest
import pytest_asyncio
from alembic.autogenerate import compare_metadata
from alembic.config import Config as AlembicConfig
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from app.core.config import settings
from app.models import Base
from httpx import AsyncClient
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import assert_safe_test_database_url
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "mfaprep20261216"
PARENT = "paymig20261215"

NEW_TABLES = ("user_recovery_codes", "password_reset_tokens")
USER_COLUMNS = ("mfa_secret", "mfa_enabled", "mfa_last_step", "mfa_enabled_at")
SENTINEL = "ZZ-SECRET-SENTINEL-ZZ"


# --------------------------------------------------------------------------
# helpers


def _source() -> str:
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    assert_safe_test_database_url(source)
    return source


async def _clinic(conn, **over) -> uuid.UUID:
    org, cid = uuid.uuid4(), uuid.uuid4()
    await _insert(conn, "organizations", {"id": org, "type": "clinic"})
    row = {
        "id": cid,
        "name": f"Clinic {cid.hex[:6]}",
        "code": cid.hex[:6].upper(),
        "slug": f"c-{cid.hex[:10]}",
        "organization_id": org,
        "client_type": "clinic",
        "type": "clinic",
    }
    row.update(over)
    await _insert(conn, "clinics", row)
    return cid


async def _user(conn, clinic: uuid.UUID, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "clinic_id": clinic,
        "email": f"u{uuid.uuid4().hex[:10]}@example.com",
        "password_hash": "x",
        "role": "admin",
        "first_name": "Test",
        "last_name": "User",
    }
    row.update(over)
    await _insert(conn, "users", row)
    return row["id"]


async def _recovery(conn, user: uuid.UUID, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "user_id": user,
        "code_hash": uuid.uuid4().hex + uuid.uuid4().hex,
    }
    row.update(over)
    await _insert(conn, "user_recovery_codes", row)
    return row["id"]


async def _reset_token(conn, user: uuid.UUID, **over) -> uuid.UUID:
    row = {
        "id": uuid.uuid4(),
        "user_id": user,
        "token_hash": uuid.uuid4().hex + uuid.uuid4().hex,
        "expires_at": datetime.now(UTC) + timedelta(minutes=30),
    }
    row.update(over)
    await _insert(conn, "password_reset_tokens", row)
    return row["id"]


async def _rejected(exc_type, constraint: str, awaitable) -> None:
    with pytest.raises(exc_type) as err:
        await awaitable
    assert err.value.constraint_name == constraint


async def _columns(conn, table: str) -> set[str]:
    rows = await conn.fetch(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = $1",
        table,
    )
    return {r[0] for r in rows}


async def _present_tables(conn) -> list[str]:
    rows = await conn.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY($1)",
        list(NEW_TABLES),
    )
    return sorted(r[0] for r in rows)


async def _row_json(
    conn, table: str, row_id: uuid.UUID, drop: tuple[str, ...] = ()
) -> dict:
    data = json.loads(
        await conn.fetchval(
            f"SELECT to_jsonb(t)::text FROM {table} t WHERE id = $1", row_id
        )
    )
    for key in drop:
        data.pop(key, None)
    return data


@pytest_asyncio.fixture(scope="module", loop_scope="session")
async def mfadb():
    """One database at head, shared by the tests that only add distinct rows."""
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        yield url, dsn
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 1. revision chain and round trip


def test_revision_sits_on_the_payments_revision_and_there_is_one_head():
    script = ScriptDirectory.from_config(
        AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    )
    assert script.get_revision(REVISION).down_revision == PARENT
    # Later revisions chain on top (owneracc20261220); there is still one head.
    assert script.get_revision("owneracc20261220").down_revision == REVISION
    assert script.get_revision("aether20261218").down_revision == "saveonce20261230"
    assert len(script.get_heads()) == 1
    assert script.get_heads() == ["aether20261218"]


@pytest.mark.asyncio
async def test_aether_migration_rls_and_downgrade_preserve_parent_objects():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "saveonce20261230")
        marketplace_order_id = uuid.uuid4()
        marketplace_item_id = uuid.uuid4()
        marketplace_order_number = f"TEST-{uuid.uuid4().hex[:12]}"
        conn = await asyncpg.connect(dsn)
        try:
            parent_objects = await conn.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' "
                "AND tablename IN ('store_orders', 'store_order_items', 'exercises')"
            )
            assert {row["tablename"] for row in parent_objects} == {
                "store_orders",
                "store_order_items",
                "exercises",
            }
            exercise_count = await conn.fetchval("SELECT count(*) FROM exercises")
            await conn.execute(
                "INSERT INTO store_orders "
                "(id, order_number, buyer_name, buyer_email, buyer_phone, address_line, "
                "city, state, pincode, taxable_paise, gst_paise, shipping_paise, total_paise) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)",
                marketplace_order_id,
                marketplace_order_number,
                "Synthetic Buyer",
                "synthetic-buyer@example.invalid",
                "0000000000",
                "Synthetic address",
                "Test City",
                "Test State",
                "000000",
                100,
                0,
                0,
                100,
            )
            await conn.execute(
                "INSERT INTO store_order_items "
                "(id, order_id, product_name, product_slug, quantity, unit_price_paise, "
                "gst_rate, line_total_paise) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8)",
                marketplace_item_id,
                marketplace_order_id,
                "Synthetic item",
                "synthetic-item",
                1,
                100,
                0,
                100,
            )
        finally:
            await conn.close()

        _alembic(url, "upgrade", "aether20261218")
        conn = await asyncpg.connect(dsn)
        try:
            status = await conn.fetch(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND c.relname = ANY($1)",
                [
                    "aether_runtime_control",
                    "aether_token_reservations",
                    "aether_provider_leases",
                ],
            )
            assert {row["relname"] for row in status} == {
                "aether_runtime_control",
                "aether_token_reservations",
                "aether_provider_leases",
            }
            assert all(
                row["relrowsecurity"] and not row["relforcerowsecurity"]
                for row in status
            )
            policies = await conn.fetchval(
                "SELECT count(*) FROM pg_policies WHERE schemaname='public' "
                "AND tablename LIKE 'aether_%'"
            )
            assert policies == 0
            assert (
                await conn.fetchval(
                    "SELECT to_regclass('public.aether_conversations') IS NOT NULL"
                )
                is False
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM pg_indexes WHERE schemaname='public' "
                    "AND tablename LIKE 'aether_%'"
                )
                >= 4
            )
        finally:
            await conn.close()

        # The documented target is the migration's direct parent. Only Aether
        # objects disappear; marketplace and exercise objects remain intact.
        _alembic(url, "downgrade", "saveonce20261230")
        conn = await asyncpg.connect(dsn)
        try:
            remaining = await conn.fetchval(
                "SELECT count(*) FROM pg_tables WHERE schemaname='public' "
                "AND tablename IN ('aether_runtime_control', 'aether_token_reservations', 'aether_provider_leases')"
            )
            assert remaining == 0
            assert (
                await conn.fetchval("SELECT count(*) FROM exercises") == exercise_count
            )
            assert (
                await conn.fetchval(
                    "SELECT to_regclass('public.store_orders') IS NOT NULL"
                )
                is True
            )
            assert (
                await conn.fetchval(
                    "SELECT to_regclass('public.store_order_items') IS NOT NULL"
                )
                is True
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM store_orders WHERE id=$1 AND order_number=$2",
                    marketplace_order_id,
                    marketplace_order_number,
                )
                == 1
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM store_order_items WHERE id=$1 AND order_id=$2",
                    marketplace_item_id,
                    marketplace_order_id,
                )
                == 1
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM pg_indexes WHERE schemaname='public' "
                    "AND tablename LIKE 'aether_%'"
                )
                == 0
            )
        finally:
            await conn.close()
        _alembic(url, "upgrade", "aether20261218")
        conn = await asyncpg.connect(dsn)
        try:
            assert (
                await conn.fetchval("SELECT version_num FROM alembic_version")
                == "aether20261218"
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM store_orders WHERE id=$1 AND order_number=$2",
                    marketplace_order_id,
                    marketplace_order_number,
                )
                == 1
            )
        finally:
            await conn.close()
        script = ScriptDirectory.from_config(
            AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
        )
        assert len(script.get_heads()) == 1
        assert script.get_heads() == ["aether20261218"]
    finally:
        await _drop_db(admin_dsn, name)


@pytest.mark.asyncio
async def test_round_trip_keeps_old_rows_and_gives_them_the_defaults():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            clinic = await _clinic(conn)
            admin = await _user(conn, clinic, role="admin")
            staff = await _user(conn, clinic, role="front_desk")
            assert not (set(USER_COLUMNS) & await _columns(conn, "users"))
            assert "mfa_policy" not in await _columns(conn, "clinics")
            assert await _present_tables(conn) == []
            users_before = [await _row_json(conn, "users", u) for u in (admin, staff)]
            clinic_before = await _row_json(conn, "clinics", clinic)
            user_count = await conn.fetchval("SELECT count(*) FROM users")
            clinic_count = await conn.fetchval("SELECT count(*) FROM clinics")
        finally:
            await conn.close()

        # up: old rows get the defaults, nothing else about them changes
        _alembic(url, "upgrade", REVISION)
        conn = await asyncpg.connect(dsn)
        try:
            assert (
                await conn.fetchval("SELECT version_num FROM alembic_version")
                == REVISION
            )
            assert await _present_tables(conn) == sorted(NEW_TABLES)
            for user_id, before in zip((admin, staff), users_before):
                after = await _row_json(conn, "users", user_id)
                assert after.pop("mfa_enabled") is False
                assert after.pop("mfa_secret") is None
                assert after.pop("mfa_last_step") is None
                assert after.pop("mfa_enabled_at") is None
                assert after == before
            clinic_after = await _row_json(conn, "clinics", clinic)
            assert clinic_after.pop("mfa_policy") == "optional"
            assert clinic_after == clinic_before
            assert await conn.fetchval("SELECT count(*) FROM users") == user_count
            assert await conn.fetchval("SELECT count(*) FROM clinics") == clinic_count
            # A row added after the upgrade, without saying anything about two-step, gets the same defaults.
            new_user = await _user(conn, clinic)
            fresh = await _row_json(conn, "users", new_user)
            assert (fresh["mfa_enabled"], fresh["mfa_secret"]) == (False, None)
            assert (await _row_json(conn, "clinics", await _clinic(conn)))[
                "mfa_policy"
            ] == "optional"
            await _recovery(conn, admin)
            await _reset_token(conn, admin)
            await conn.execute("DELETE FROM users WHERE id = $1", new_user)
        finally:
            await conn.close()

        # down to the previous named revision: columns and tables gone, old rows intact
        _alembic(url, "downgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            assert (
                await conn.fetchval("SELECT version_num FROM alembic_version") == PARENT
            )
            assert await _present_tables(conn) == []
            assert not (set(USER_COLUMNS) & await _columns(conn, "users"))
            assert "mfa_policy" not in await _columns(conn, "clinics")
            for user_id, before in zip((admin, staff), users_before):
                assert await _row_json(conn, "users", user_id) == before
            assert await _row_json(conn, "clinics", clinic) == clinic_before
            leftovers = await conn.fetchval(
                "SELECT count(*) FROM pg_constraint WHERE conname = ANY($1)",
                ["ck_users_mfa_enabled_needs_secret", "ck_clinics_mfa_policy"],
            )
            assert leftovers == 0
        finally:
            await conn.close()

        # up again
        _alembic(url, "upgrade", REVISION)
        conn = await asyncpg.connect(dsn)
        try:
            assert (
                await conn.fetchval("SELECT version_num FROM alembic_version")
                == REVISION
            )
            assert await _present_tables(conn) == sorted(NEW_TABLES)
            assert (
                await conn.fetchval(
                    "SELECT mfa_enabled FROM users WHERE id = $1", admin
                )
                is False
            )
            assert (
                await conn.fetchval(
                    "SELECT mfa_policy FROM clinics WHERE id = $1", clinic
                )
                == "optional"
            )
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 2. constraints, one accepted and one rejected row each


@pytest.mark.asyncio
async def test_two_step_cannot_be_on_without_a_secret(mfadb):
    _, dsn = mfadb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        ok = await _user(conn, clinic, mfa_enabled=True, mfa_secret="encrypted-secret")
        assert (
            await conn.fetchval("SELECT mfa_enabled FROM users WHERE id = $1", ok)
            is True
        )
        # off without a secret, and a pending secret while still off, are both allowed
        await _user(conn, clinic, mfa_enabled=False, mfa_secret=None)
        await _user(conn, clinic, mfa_enabled=False, mfa_secret="pending-secret")
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_users_mfa_enabled_needs_secret",
            _user(conn, clinic, mfa_enabled=True, mfa_secret=None),
        )
        # Switching it on without a secret on an existing row is refused too.
        plain = await _user(conn, clinic)
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_users_mfa_enabled_needs_secret",
            conn.execute("UPDATE users SET mfa_enabled = true WHERE id = $1", plain),
        )
        # Clearing the secret of an enrolled user is refused (a reset must switch it off too).
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_users_mfa_enabled_needs_secret",
            conn.execute("UPDATE users SET mfa_secret = NULL WHERE id = $1", ok),
        )
        await conn.execute(
            "UPDATE users SET mfa_enabled = false, mfa_secret = NULL WHERE id = $1", ok
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_clinic_policy_is_one_of_three_values(mfadb):
    _, dsn = mfadb
    conn = await asyncpg.connect(dsn)
    try:
        for policy in ("optional", "admins", "everyone"):
            clinic = await _clinic(conn, mfa_policy=policy)
            assert (
                await conn.fetchval(
                    "SELECT mfa_policy FROM clinics WHERE id = $1", clinic
                )
                == policy
            )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_clinics_mfa_policy",
            _clinic(conn, mfa_policy="required"),
        )
        await _rejected(
            asyncpg.CheckViolationError,
            "ck_clinics_mfa_policy",
            _clinic(conn, mfa_policy=""),
        )
        clinic = await _clinic(conn)
        with pytest.raises(asyncpg.NotNullViolationError):
            await conn.execute(
                "UPDATE clinics SET mfa_policy = NULL WHERE id = $1", clinic
            )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_recovery_code_constraints(mfadb):
    _, dsn = mfadb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        user = await _user(conn, clinic)
        other = await _user(conn, clinic)
        same = "a" * 64
        await _recovery(conn, user, code_hash=same)
        # the same hash for another user is fine, for the same user it is not
        await _recovery(conn, other, code_hash=same)
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_user_recovery_codes_user_id_code_hash",
            _recovery(conn, user, code_hash=same),
        )
        # a user without any row for the hash, and 64 characters exactly, are accepted; 65 is not
        await _recovery(conn, user, code_hash="b" * 64)
        with pytest.raises(asyncpg.StringDataRightTruncationError):
            await _recovery(conn, user, code_hash="c" * 65)
        with pytest.raises(asyncpg.NotNullViolationError):
            await conn.execute(
                "INSERT INTO user_recovery_codes (id, user_id, code_hash) VALUES ($1, $2, NULL)",
                uuid.uuid4(),
                user,
            )
        # the user must exist
        await _rejected(
            asyncpg.ForeignKeyViolationError,
            "fk_user_recovery_codes_user_id",
            _recovery(conn, uuid.uuid4()),
        )
        # used_at is empty and created_at is filled by default
        row = await conn.fetchrow(
            "SELECT used_at, created_at FROM user_recovery_codes WHERE code_hash = $1",
            "b" * 64,
        )
        assert row["used_at"] is None and row["created_at"] is not None
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_reset_token_constraints(mfadb):
    _, dsn = mfadb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        user = await _user(conn, clinic)
        other = await _user(conn, clinic)
        same = "d" * 64
        await _reset_token(conn, user, token_hash=same)
        # unique across all users
        await _rejected(
            asyncpg.UniqueViolationError,
            "uq_password_reset_tokens_token_hash",
            _reset_token(conn, other, token_hash=same),
        )
        await _reset_token(
            conn, user, token_hash="e" * 64
        )  # a second token for one user is fine
        with pytest.raises(asyncpg.StringDataRightTruncationError):
            await _reset_token(conn, user, token_hash="f" * 65)
        with pytest.raises(asyncpg.NotNullViolationError):
            await conn.execute(
                "INSERT INTO password_reset_tokens (id, user_id, token_hash, expires_at) "
                "VALUES ($1, $2, $3, NULL)",
                uuid.uuid4(),
                user,
                "9" * 64,
            )
        await _rejected(
            asyncpg.ForeignKeyViolationError,
            "fk_password_reset_tokens_user_id",
            _reset_token(conn, uuid.uuid4()),
        )
        row = await conn.fetchrow(
            "SELECT used_at, created_at FROM password_reset_tokens WHERE token_hash = $1",
            same,
        )
        assert row["used_at"] is None and row["created_at"] is not None
        # the user_id index exists under its own name
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM pg_indexes WHERE indexname = 'ix_password_reset_tokens_user_id' "
                "AND tablename = 'password_reset_tokens'"
            )
            == 1
        )
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_every_constraint_and_index_has_a_given_name(mfadb):
    _, dsn = mfadb
    conn = await asyncpg.connect(dsn)
    try:
        names = {
            r[0]
            for r in await conn.fetch(
                "SELECT conname FROM pg_constraint WHERE conrelid = ANY($1::regclass[]) AND contype <> 'n'",
                list(NEW_TABLES),
            )
        }
        assert names == {
            "pk_user_recovery_codes",
            "fk_user_recovery_codes_user_id",
            "uq_user_recovery_codes_user_id_code_hash",
            "pk_password_reset_tokens",
            "fk_password_reset_tokens_user_id",
            "uq_password_reset_tokens_token_hash",
            # NOT NULL constraints are not listed by Postgres 16 in pg_constraint
        }
        indexes = {
            r[0]
            for r in await conn.fetch(
                "SELECT indexname FROM pg_indexes WHERE tablename = ANY($1)",
                list(NEW_TABLES),
            )
        }
        assert indexes == {
            "pk_user_recovery_codes",
            "uq_user_recovery_codes_user_id_code_hash",
            "pk_password_reset_tokens",
            "uq_password_reset_tokens_token_hash",
            "ix_password_reset_tokens_user_id",
        }
    finally:
        await conn.close()


# --------------------------------------------------------------------------
# 3. cascade on user delete


@pytest.mark.asyncio
async def test_deleting_a_user_deletes_its_codes_and_tokens_and_only_those(mfadb):
    _, dsn = mfadb
    conn = await asyncpg.connect(dsn)
    try:
        clinic = await _clinic(conn)
        gone = await _user(conn, clinic)
        kept = await _user(conn, clinic)
        for user in (gone, kept):
            await _recovery(conn, user)
            await _recovery(conn, user)
            await _reset_token(conn, user)
        await conn.execute("DELETE FROM users WHERE id = $1", gone)
        for table in NEW_TABLES:
            assert (
                await conn.fetchval(
                    f"SELECT count(*) FROM {table} WHERE user_id = $1", gone
                )
                == 0
            )
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM user_recovery_codes WHERE user_id = $1", kept
            )
            == 2
        )
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM password_reset_tokens WHERE user_id = $1", kept
            )
            == 1
        )
        # deleting the clinic removes its users (existing behaviour) and so their rows too
        await conn.execute("DELETE FROM clinics WHERE id = $1", clinic)
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM user_recovery_codes WHERE user_id = $1", kept
            )
            == 0
        )
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM password_reset_tokens WHERE user_id = $1", kept
            )
            == 0
        )
    finally:
        await conn.close()


# --------------------------------------------------------------------------
# 4. row level security


@pytest.mark.asyncio
async def test_row_level_security_is_on_without_policies_or_force(mfadb):
    _, dsn = mfadb
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE relkind = 'r' AND relname = ANY($1)",
            list(NEW_TABLES),
        )
        assert sorted(r["relname"] for r in rows) == sorted(NEW_TABLES)
        assert all(r["relrowsecurity"] for r in rows)
        assert not any(r["relforcerowsecurity"] for r in rows)
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM pg_policies WHERE tablename = ANY($1)",
                list(NEW_TABLES),
            )
            == 0
        )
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
    """Differences for the two new tables, and for users / clinics only where they
    concern the columns, constraint and index names added by this revision."""
    watched = set(NEW_TABLES) | {"users", "clinics"}

    def include_name(name, type_, parent_names):
        return name in watched if type_ == "table" else True

    def include_object(obj, name, type_, reflected, compare_to):
        if type_ == "table":
            return name in watched
        table = getattr(obj, "table", None)
        return table is None or table.name in watched

    context = MigrationContext.configure(
        sync_conn,
        opts={
            "compare_type": True,
            "compare_server_default": True,
            "include_name": include_name,
            "include_object": include_object,
        },
    )
    diffs = [repr(d) for d in _flatten(compare_metadata(context, Base.metadata))]
    return [
        d
        for d in diffs
        if "mfa" in d or "user_recovery_codes" in d or "password_reset_tokens" in d
    ]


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
                await raw.execute(
                    "ALTER TABLE clinics ALTER COLUMN mfa_policy TYPE varchar(20)"
                )
                await raw.execute("ALTER TABLE users DROP COLUMN mfa_last_step")
                await raw.execute(
                    "ALTER TABLE password_reset_tokens ALTER COLUMN used_at SET NOT NULL"
                )
                await raw.execute("DROP INDEX ix_password_reset_tokens_user_id")
            finally:
                await raw.close()
            async with engine.connect() as conn:
                diffs = await conn.run_sync(_model_vs_database)
            joined = "\n".join(diffs)
            assert "mfa_policy" in joined
            assert "mfa_last_step" in joined
            assert "used_at" in joined
            assert "ix_password_reset_tokens_user_id" in joined
        finally:
            await engine.dispose()
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 6. the demo reset still works


@pytest.mark.asyncio
async def test_demo_reset_still_works_with_rows_in_the_new_tables():
    from tests.seed import DEMO_DOMAIN, DEMO_SLUG

    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        conn = await asyncpg.connect(dsn)
        try:
            demo = await _clinic(conn, slug=DEMO_SLUG, mfa_policy="admins")
            demo_user = await _user(
                conn,
                demo,
                email=f"admin@{DEMO_DOMAIN}",
                mfa_enabled=True,
                mfa_secret="s",
            )
            await _insert(
                conn,
                "memberships",
                {"user_id": demo_user, "clinic_id": demo, "role": "admin"},
            )
            await _recovery(conn, demo_user)
            await _reset_token(conn, demo_user)
            # a stray demo account without any clinic, and a real clinic that must survive
            stray = await _user(conn, None, email=f"old@{DEMO_DOMAIN}")
            await _reset_token(conn, stray)
            real = await _clinic(conn)
            real_user = await _user(conn, real, email="real@example.com")
            await _insert(
                conn,
                "memberships",
                {"user_id": real_user, "clinic_id": real, "role": "admin"},
            )
            await _recovery(conn, real_user)
            await _reset_token(conn, real_user)
        finally:
            await conn.close()

        env = os.environ.copy()
        env.update(DEBUG="false", DATABASE_URL=url)
        env.pop("TEST_DATABASE_URL", None)
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "import asyncio; from tests.seed import reset_demo; asyncio.run(reset_demo())",
            cwd=BACKEND_DIR,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        assert process.returncode == 0, stdout.decode() + stderr.decode()
        assert b"deleted" in stdout

        conn = await asyncpg.connect(dsn)
        try:
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM clinics WHERE slug = $1", DEMO_SLUG
                )
                == 0
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM users WHERE email LIKE $1", f"%@{DEMO_DOMAIN}"
                )
                == 0
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM user_recovery_codes WHERE user_id = $1",
                    demo_user,
                )
                == 0
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM password_reset_tokens WHERE user_id = ANY($1)",
                    [demo_user, stray],
                )
                == 0
            )
            # nothing of the real clinic was touched
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM users WHERE id = $1", real_user
                )
                == 1
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM user_recovery_codes WHERE user_id = $1",
                    real_user,
                )
                == 1
            )
            assert (
                await conn.fetchval(
                    "SELECT count(*) FROM password_reset_tokens WHERE user_id = $1",
                    real_user,
                )
                == 1
            )
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


# --------------------------------------------------------------------------
# 7. nothing new is ever returned by an API answer

FORBIDDEN_KEYS = set(USER_COLUMNS) | {"code_hash", "token_hash", "mfa_policy_secret"}


def _all_schema_classes():
    import importlib
    import pkgutil

    import app.schemas as schemas_pkg

    for module in pkgutil.iter_modules(schemas_pkg.__path__):
        importlib.import_module(f"app.schemas.{module.name}")

    seen, stack = set(), [BaseModel]
    while stack:
        cls = stack.pop()
        for sub in cls.__subclasses__():
            if sub not in seen:
                seen.add(sub)
                stack.append(sub)
    return [c for c in seen if c.__module__.startswith("app.")]


def _keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _keys(v)
    elif isinstance(value, list):
        for item in value:
            yield from _keys(item)


def test_no_response_schema_has_a_two_step_or_reset_field():
    classes = _all_schema_classes()
    assert len(classes) > 50  # the scan really found the schemas
    offenders = []
    for cls in classes:
        # Control Center's operator view (OperatorOut.mfa_enabled) reads platform_operators,
        # a different table from users.
        if cls.__module__ == "app.api.v1.platform_api":
            continue
        for field_name in cls.model_fields:
            if field_name in FORBIDDEN_KEYS:
                offenders.append(f"{cls.__module__}.{cls.__name__}.{field_name}")
    assert offenders == []


@pytest.mark.asyncio
async def test_api_answers_never_contain_the_new_user_columns(
    client: AsyncClient, db_session, auth_headers
):
    prefix = settings.API_V1_PREFIX
    me = await client.get(f"{prefix}/auth/me", headers=auth_headers)
    assert me.status_code == 200
    admin_id = me.json()["data"]["user"]["id"]

    # Fill every new column of the signed-in admin with recognisable values.
    await db_session.execute(
        text(
            "UPDATE users SET mfa_secret = :s, mfa_enabled = true, mfa_last_step = 123456, "
            "mfa_enabled_at = now() WHERE id = :id"
        ),
        {"s": SENTINEL, "id": admin_id},
    )
    await db_session.execute(
        text(
            "INSERT INTO user_recovery_codes (id, user_id, code_hash) VALUES (:i, :u, :h)"
        ),
        {"i": uuid.uuid4(), "u": admin_id, "h": SENTINEL.lower().ljust(64, "0")},
    )
    await db_session.execute(
        text(
            "INSERT INTO password_reset_tokens (id, user_id, token_hash, expires_at) "
            "VALUES (:i, :u, :h, now() + interval '30 minutes')"
        ),
        {"i": uuid.uuid4(), "u": admin_id, "h": SENTINEL.lower().ljust(63, "1") + "x"},
    )
    await db_session.commit()
    try:
        answers = {
            "me": await client.get(f"{prefix}/auth/me", headers=auth_headers),
            "users": await client.get(f"{prefix}/users", headers=auth_headers),
            "user_access": await client.get(
                f"{prefix}/users/{admin_id}/access", headers=auth_headers
            ),
            "user_tools": await client.get(
                f"{prefix}/users/{admin_id}/tools", headers=auth_headers
            ),
            "platform_me": await client.get(f"{prefix}/me", headers=auth_headers),
            "login": await client.post(
                f"{prefix}/auth/login",
                json={"email": "admin@avtest.com", "password": "Password123!"},
            ),
        }
        for label, response in answers.items():
            # AUTH-b: with two-step on, the password step answers with a challenge, not a token.
            expected = 400 if label == "login" else 200
            assert response.status_code == expected, (
                label,
                response.status_code,
                response.text[:200],
            )
            body = response.json()
            assert not (set(_keys(body)) & FORBIDDEN_KEYS), label
            lowered = response.text.lower()
            assert SENTINEL.lower() not in lowered, label
            assert "123456" not in {str(v) for v in _scalars(body)}, label
    finally:
        await db_session.execute(
            text("DELETE FROM user_recovery_codes WHERE user_id = :id"),
            {"id": admin_id},
        )
        await db_session.execute(
            text("DELETE FROM password_reset_tokens WHERE user_id = :id"),
            {"id": admin_id},
        )
        await db_session.execute(
            text(
                "UPDATE users SET mfa_enabled = false, mfa_secret = NULL, mfa_last_step = NULL, "
                "mfa_enabled_at = NULL WHERE id = :id"
            ),
            {"id": admin_id},
        )
        await db_session.commit()


def _scalars(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _scalars(v)
    elif isinstance(value, list):
        for item in value:
            yield from _scalars(item)
    else:
        yield value
