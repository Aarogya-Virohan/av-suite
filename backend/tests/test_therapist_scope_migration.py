"""Migration psyscope20261210: therapists' screening.view / screening.refer rows
that say "own" become "all"; none, all, admin and front desk rows are untouched,
no row is inserted. Runs on a throw-away database: upgrade, downgrade, upgrade."""

from __future__ import annotations

import importlib.util
import uuid

import asyncpg
import pytest

from app.core.config import settings
from tests.test_cred_migration import _clinic, _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "psyscope20261210"
PARENT = "patientform20261208"

_spec = importlib.util.spec_from_file_location(
    "psyscope_rev", BACKEND_DIR / "alembic/versions/20261210_therapist_screening_scope.py"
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
async def test_round_trip_changes_only_therapist_own_rows(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            org = uuid.uuid4()
            await _insert(conn, "organizations", {"id": org, "type": "clinic"})
            clinic = await _clinic(conn, org, "PSY")

            both_own = await _user(conn, clinic, "therapist")
            await _row(conn, clinic, both_own, "screening.view", "own")
            await _row(conn, clinic, both_own, "screening.refer", "own")
            await _row(conn, clinic, both_own, "screening.assign", "all")
            mixed = await _user(conn, clinic, "therapist")          # refer was switched off on purpose
            await _row(conn, clinic, mixed, "screening.view", "own")
            await _row(conn, clinic, mixed, "screening.refer", "none")
            switched_off = await _user(conn, clinic, "therapist")   # both none
            await _row(conn, clinic, switched_off, "screening.view", "none")
            await _row(conn, clinic, switched_off, "screening.refer", "none")
            already_all = await _user(conn, clinic, "therapist")
            await _row(conn, clinic, already_all, "screening.view", "all")
            no_rows = await _user(conn, clinic, "therapist")        # follows the tool switch: nothing inserted
            inactive = await _user(conn, clinic, "therapist", active=False)
            await _row(conn, clinic, inactive, "screening.view", "own")
            admin = await _user(conn, clinic, "admin")
            await _row(conn, clinic, admin, "screening.view", "own")
            desk = await _user(conn, clinic, "front_desk")
            await _row(conn, clinic, desk, "screening.view", "own")
            other_cap = await _user(conn, clinic, "therapist")      # not a screening answers key
            await _row(conn, clinic, other_cap, "screening.configure", "own")
        finally:
            await conn.close()

        out = _alembic(url, "upgrade", REVISION)
        assert "therapist screening scope: 3 rows own->all" in out

        conn = await asyncpg.connect(dsn)
        try:
            assert await _scopes(conn, both_own) == {
                "screening.view": "all", "screening.refer": "all", "screening.assign": "all"}
            assert await _scopes(conn, mixed) == {"screening.view": "all", "screening.refer": "none"}
            assert await _scopes(conn, switched_off) == {"screening.view": "none", "screening.refer": "none"}
            assert await _scopes(conn, already_all) == {"screening.view": "all"}
            assert await _scopes(conn, no_rows) == {}
            assert await _scopes(conn, inactive) == {"screening.view": "own"}
            assert await _scopes(conn, admin) == {"screening.view": "own"}
            assert await _scopes(conn, desk) == {"screening.view": "own"}
            assert await _scopes(conn, other_cap) == {"screening.configure": "own"}
            snapshot = await conn.fetch(
                "SELECT user_id, capability_key, scope::text FROM user_permissions ORDER BY 1, 2")
        finally:
            await conn.close()

        # Down keeps the rows and the log says so.
        down = _alembic(url, "downgrade", PARENT)
        assert "left in place" in down
        # Up again: nothing more to change.
        again = _alembic(url, "upgrade", "head")
        assert "therapist screening scope: 0 rows own->all" in again
        conn = await asyncpg.connect(dsn)
        try:
            assert await conn.fetch(
                "SELECT user_id, capability_key, scope::text FROM user_permissions ORDER BY 1, 2") == snapshot
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)
