"""Migration cred20261201 (D-045 / D-047): users.must_change_password,
users.token_version, unique lower(clinics.code), and the duplicate pre-check.

Runs on a throw-away database holding rows like prod's: upgrade, downgrade,
upgrade again, and a refusal when two clinics share a code apart from case.
"""

from __future__ import annotations

import subprocess
import uuid

import asyncpg
import pytest
from sqlalchemy.engine import make_url

from app.core.config import settings
from tests.test_d043_migration import _insert
from tests.test_s2_migration import _alembic, _connection_strings

REVISION = "cred20261201"
PARENT = "brnum20261127"


async def _make_db(source: str):
    admin_dsn = _connection_strings(source)
    name = f"av_cred_migration_{uuid.uuid4().hex[:16]}"
    admin = await asyncpg.connect(admin_dsn)
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()
    url = make_url(source).set(database=name).render_as_string(hide_password=False)
    return admin_dsn, name, url, url.replace("+asyncpg", "")


async def _drop_db(admin_dsn: str, name: str) -> None:
    admin = await asyncpg.connect(admin_dsn)
    try:
        await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    finally:
        await admin.close()


async def _clinic(conn, org, code: str) -> uuid.UUID:
    cid = uuid.uuid4()
    await _insert(conn, "clinics", {"id": cid, "name": f"Clinic {code}", "code": code,
                                    "slug": f"c-{uuid.uuid4().hex[:10]}", "organization_id": org,
                                    "client_type": "clinic", "type": "clinic"})
    return cid


@pytest.mark.asyncio
async def test_columns_index_round_trip_and_existing_users_unchanged(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, database_url, dsn = await _make_db(source)
    try:
        _alembic(database_url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        org = uuid.uuid4()
        try:
            await _insert(conn, "organizations", {"id": org, "type": "clinic"})
            clinic = await _clinic(conn, org, "ADP")
            await _clinic(conn, org, "SPC")
            users = []
            for i in range(3):
                uid = uuid.uuid4()
                users.append(uid)
                await _insert(conn, "users", {"id": uid, "email": f"old{i}-{uuid.uuid4().hex[:5]}@x.in",
                                              "clinic_id": clinic})
        finally:
            await conn.close()

        _alembic(database_url, "upgrade", REVISION)
        conn = await asyncpg.connect(dsn)
        try:
            rows = await conn.fetch("SELECT must_change_password, token_version FROM users")
            # No existing clinic is locked out and no session is ended by the deploy.
            assert len(rows) == 3
            assert all(r["must_change_password"] is False and r["token_version"] == 0 for r in rows)
            assert await conn.fetchval("SELECT count(*) FROM pg_indexes WHERE indexname = 'uq_clinics_code_lower'") == 1
            # Same code in another letter case is now refused; the old exact index stays too.
            with pytest.raises(asyncpg.UniqueViolationError):
                await _clinic(conn, org, "adp")
            with pytest.raises(asyncpg.UniqueViolationError):
                await _clinic(conn, org, "ADP")
            await _clinic(conn, org, "NEW1")
        finally:
            await conn.close()

        out = _alembic(database_url, "downgrade", PARENT)
        assert PARENT in out
        conn = await asyncpg.connect(dsn)
        try:
            cols = {r["column_name"] for r in await conn.fetch(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'users'")}
            assert not cols & {"must_change_password", "token_version"}
            assert await conn.fetchval("SELECT count(*) FROM pg_indexes WHERE indexname = 'uq_clinics_code_lower'") == 0
            # Data survives the downgrade; the lower-case twin is allowed again.
            assert await conn.fetchval("SELECT count(*) FROM users") == 3
            await _clinic(conn, org, "adp")
            await conn.execute("DELETE FROM clinics WHERE code = 'adp'")
        finally:
            await conn.close()

        _alembic(database_url, "upgrade", "head")
        conn = await asyncpg.connect(dsn)
        try:
            cols = {r["column_name"] for r in await conn.fetch(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'users'")}
            assert {"must_change_password", "token_version"} <= cols
            assert await conn.fetchval("SELECT count(*) FROM pg_indexes WHERE indexname = 'uq_clinics_code_lower'") == 1
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


@pytest.mark.asyncio
async def test_duplicate_codes_stop_the_migration_with_a_clear_message(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, database_url, dsn = await _make_db(source)
    try:
        _alembic(database_url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        org = uuid.uuid4()
        try:
            await _insert(conn, "organizations", {"id": org, "type": "clinic"})
            await _clinic(conn, org, "ADP")
            await _clinic(conn, org, "adp")      # allowed by the old case-sensitive constraint
            await _clinic(conn, org, "Spc")
            await _clinic(conn, org, "SPC")
            await _clinic(conn, org, "OK1")
        finally:
            await conn.close()

        with pytest.raises(subprocess.CalledProcessError) as caught:
            _alembic(database_url, "upgrade", REVISION)
        message = (caught.value.stderr or "") + (caught.value.stdout or "")
        assert "cred20261201 stopped" in message
        assert "ADP" in message and "SPC" in message
        assert "OK1" not in message
        assert "Nothing was changed or renamed" in message

        # Nothing changed: still at the parent revision, no column, no index, codes untouched.
        assert PARENT in _alembic(database_url, "current")
        conn = await asyncpg.connect(dsn)
        try:
            cols = {r["column_name"] for r in await conn.fetch(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'users'")}
            assert not cols & {"must_change_password", "token_version"}
            assert await conn.fetchval("SELECT count(*) FROM pg_indexes WHERE indexname = 'uq_clinics_code_lower'") == 0
            assert sorted(r["code"] for r in await conn.fetch("SELECT code FROM clinics")) == [
                "ADP", "OK1", "SPC", "Spc", "adp"]

            # After the clinics are fixed by hand the same migration goes through.
            await conn.execute("UPDATE clinics SET code = 'ADP2' WHERE code = 'adp'")
            await conn.execute("UPDATE clinics SET code = 'SPC2' WHERE code = 'Spc'")
        finally:
            await conn.close()
        _alembic(database_url, "upgrade", REVISION)
        assert REVISION in _alembic(database_url, "current")
    finally:
        await _drop_db(admin_dsn, name)
