"""Migration psyadm20261209: active admins of clinics with Psychosocial on get
"See screening answers" (screening.view / screening.refer = all).
Runs on a throw-away database: upgrade, downgrade, upgrade."""

from __future__ import annotations

import importlib.util
import uuid

import asyncpg
import pytest

from app.core.config import settings
from tests.test_cred_migration import _clinic, _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "psyadm20261209"
PARENT = "elreg20261209"

_spec = importlib.util.spec_from_file_location(
    "psyadm_rev", BACKEND_DIR / "alembic/versions/20261209_admin_screening_answers.py"
)
rev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rev)


def test_revision_chain():
    assert rev.revision == REVISION and rev.down_revision == PARENT


async def _user(conn, clinic, role: str, *, active: bool = True) -> uuid.UUID:
    uid = uuid.uuid4()
    await _insert(conn, "users", {"id": uid, "email": f"{uid.hex[:10]}@x.in", "clinic_id": clinic,
                                  "is_active": active})
    await _insert(conn, "memberships", {"id": uuid.uuid4(), "user_id": uid, "clinic_id": clinic, "role": role})
    return uid


async def _row(conn, clinic, user, key, scope):
    await conn.execute(
        "INSERT INTO user_permissions (id, clinic_id, user_id, capability_key, scope) "
        "VALUES ($1, $2, $3, $4, $5::capability_scope)",
        uuid.uuid4(), clinic, user, key, scope,
    )


async def _scopes(conn, user) -> dict[str, str]:
    rows = await conn.fetch(
        "SELECT capability_key, scope::text AS scope FROM user_permissions "
        "WHERE user_id = $1 AND capability_key LIKE 'screening.%'", user)
    return {r["capability_key"]: r["scope"] for r in rows}


@pytest.mark.asyncio
async def test_round_trip_grants_only_active_admins_where_the_tool_is_on(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            org = uuid.uuid4()
            await _insert(conn, "organizations", {"id": org, "type": "clinic"})
            on_clinic = await _clinic(conn, org, "PSY")
            off_clinic = await _clinic(conn, org, "NOP")  # Psychosocial not in the plan
            for clinic in (on_clinic,):
                await conn.execute(
                    "INSERT INTO workspace_products (id, clinic_id, product_id, status, source) "
                    "VALUES ($1, $2, 'psycho-social-screening', 'enabled', 'direct')", uuid.uuid4(), clinic)

            plain = await _user(conn, on_clinic, "admin")              # no rows: follows the template
            own = await _user(conn, on_clinic, "admin")                # had "own"
            stripped = await _user(conn, on_clinic, "admin")           # tool back on, answers still none
            await _row(conn, on_clinic, own, "screening.view", "own")
            await _row(conn, on_clinic, stripped, "screening.view", "none")
            tool_off = await _user(conn, on_clinic, "admin")           # admin switched the tool off
            await _row(conn, on_clinic, tool_off, "screening.assign", "none")
            inactive = await _user(conn, on_clinic, "admin", active=False)
            no_plan = await _user(conn, off_clinic, "admin")
            therapist = await _user(conn, on_clinic, "therapist")
            await _row(conn, on_clinic, therapist, "screening.view", "own")
            desk = await _user(conn, on_clinic, "front_desk")
        finally:
            await conn.close()

        out = _alembic(url, "upgrade", REVISION)
        assert "admin screening answers: 3 admins granted" in out

        conn = await asyncpg.connect(dsn)
        try:
            both = {"screening.view": "all", "screening.refer": "all"}
            assert await _scopes(conn, plain) == both
            assert await _scopes(conn, own) == both
            assert await _scopes(conn, stripped) == both
            assert await _scopes(conn, tool_off) == {"screening.assign": "none"}
            assert await _scopes(conn, inactive) == {}
            assert await _scopes(conn, no_plan) == {}
            assert await _scopes(conn, therapist) == {"screening.view": "own"}
            assert await _scopes(conn, desk) == {}
            snapshot = await conn.fetch("SELECT user_id, capability_key, scope::text FROM user_permissions ORDER BY 1, 2")
        finally:
            await conn.close()

        # Down keeps the rows (they say what the app now shows) and the log says so.
        down = _alembic(url, "downgrade", PARENT)
        assert "left in place" in down
        # Up again: nothing more to grant.
        again = _alembic(url, "upgrade", REVISION)
        assert "admin screening answers: 0 admins granted" in again
        conn = await asyncpg.connect(dsn)
        try:
            assert await conn.fetch(
                "SELECT user_id, capability_key, scope::text FROM user_permissions ORDER BY 1, 2") == snapshot
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)
