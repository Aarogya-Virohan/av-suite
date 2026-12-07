"""L-OPW migration opw20261207: platform_operators.must_change_password.

up / down / up on a disposable local PostgreSQL, with an operator that exists
before the migration: it must come out with the flag false, and survive the
downgrade and the second upgrade unchanged.
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import asyncpg
import pytest
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy.engine import make_url

from app.core.config import settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
OPW_REVISION = "opw20261207"
OPW_PARENT = "nameprefix20261206"


def _alembic(database_url: str, command: str, target: str | None = None) -> str:
    env = os.environ.copy()
    env.update(DEBUG="false", DATABASE_URL=database_url)
    env.pop("TEST_DATABASE_URL", None)
    args = [sys.executable, "-m", "alembic", command]
    if target is not None:
        args.append(target)
    result = subprocess.run(args, cwd=BACKEND_DIR, env=env, check=True, capture_output=True, text=True)
    return result.stdout + result.stderr


async def _column(conn):
    return await conn.fetchrow(
        "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
        "WHERE table_name='platform_operators' AND column_name='must_change_password'"
    )


@pytest.mark.asyncio
async def test_opw_migration_up_down_up_keeps_existing_operators(test_database_url_safety_check):
    script = ScriptDirectory.from_config(AlembicConfig(str(BACKEND_DIR / "alembic.ini")))
    assert script.get_revision(OPW_REVISION).down_revision == OPW_PARENT

    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    url = make_url(source)
    if url.get_backend_name() != "postgresql" or (url.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Migration validation requires disposable local PostgreSQL")
    admin_dsn = url.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
    name = f"av_opw_migration_{uuid.uuid4().hex[:16]}"
    admin = await asyncpg.connect(admin_dsn)
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()
    database_url = url.set(database=name).render_as_string(hide_password=False)
    plain = database_url.replace("+asyncpg", "")
    existing = uuid.uuid4()
    try:
        _alembic(database_url, "upgrade", OPW_PARENT)
        conn = await asyncpg.connect(plain)
        try:
            assert await _column(conn) is None
            await conn.execute(
                "INSERT INTO platform_operators (id, email, password_hash, name, role, is_active, mfa_enabled, token_version) "
                "VALUES ($1, 'old@example.com', 'hash-before', 'Old Operator', 'owner', true, true, 3)",
                existing,
            )
        finally:
            await conn.close()

        _alembic(database_url, "upgrade", OPW_REVISION)
        conn = await asyncpg.connect(plain)
        try:
            column = await _column(conn)
            assert column["data_type"] == "boolean" and column["is_nullable"] == "NO"
            assert column["column_default"] == "false"
            # Existing operator: untouched, flag false.
            row = await conn.fetchrow("SELECT * FROM platform_operators WHERE id=$1", existing)
            assert row["must_change_password"] is False
            assert (row["email"], row["password_hash"], row["token_version"], row["mfa_enabled"]) == ("old@example.com", "hash-before", 3, True)
            # A row inserted without the column also gets false.
            fresh = uuid.uuid4()
            await conn.execute(
                "INSERT INTO platform_operators (id, email, password_hash, name, role) VALUES ($1, 'new@example.com', 'h', 'New', 'support')",
                fresh,
            )
            assert await conn.fetchval("SELECT must_change_password FROM platform_operators WHERE id=$1", fresh) is False
            await conn.execute("DELETE FROM platform_operators WHERE id=$1", fresh)
        finally:
            await conn.close()

        _alembic(database_url, "downgrade", OPW_PARENT)
        conn = await asyncpg.connect(plain)
        try:
            assert await _column(conn) is None
            row = await conn.fetchrow("SELECT email, password_hash, token_version FROM platform_operators WHERE id=$1", existing)
            assert tuple(row) == ("old@example.com", "hash-before", 3)
        finally:
            await conn.close()

        _alembic(database_url, "upgrade", "head")
        conn = await asyncpg.connect(plain)
        try:
            assert (await _column(conn)) is not None
            assert await conn.fetchval("SELECT must_change_password FROM platform_operators WHERE id=$1", existing) is False
        finally:
            await conn.close()
        assert _alembic(database_url, "heads").count("(head)") == 1
        head_id = _alembic(database_url, "heads").split()[0]
        assert head_id in _alembic(database_url, "current")
    finally:
        admin = await asyncpg.connect(admin_dsn)
        try:
            await admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=$1 AND pid<>pg_backend_pid()", name)
            await admin.execute(f'DROP DATABASE IF EXISTS "{name}"')
        finally:
            await admin.close()
