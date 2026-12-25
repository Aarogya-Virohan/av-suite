"""Revision exttr20261225: exercise_translations.

On a throw-away database built by Alembic: up / down / up with the library in
place, the constraints, row level security, the cascade, and model = migration.
"""

from __future__ import annotations

import uuid

import asyncpg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.ext.asyncio import create_async_engine

from app.models import Base
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_payments_migration import _source
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "exttr20261225"
PARENT = "elfix20261224"
TABLE = "exercise_translations"

pytestmark = pytest.mark.asyncio


async def test_up_down_up_constraints_rls_and_model():
    script = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT
    assert len(script.get_heads()) == 1
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            fingerprint = "SELECT md5(string_agg(e::text, '|' ORDER BY id)) FROM exercises e"
            library = await conn.fetchval(fingerprint)
            exercise = await conn.fetchval("SELECT id FROM exercises WHERE clinic_id IS NULL ORDER BY id LIMIT 1")
            assert library and exercise

            async def add(**over):
                await _insert(conn, TABLE, {"id": uuid.uuid4(), "exercise_id": exercise, "lang": "hi",
                                            "title": "पुल", "source_hash": "0" * 64, **over})

            _alembic(url, "upgrade", REVISION)
            await add()
            _alembic(url, "downgrade", PARENT)
            assert await conn.fetchval(f"SELECT to_regclass('{TABLE}')") is None
            _alembic(url, "upgrade", REVISION)
            assert await conn.fetchval(f"SELECT count(*) FROM {TABLE}") == 0
            assert await conn.fetchval(fingerprint) == library

            await add()
            await add(lang="ur")
            for bad, constraint in (
                ({}, "uq_exercise_translations_exercise_lang"),
                ({"exercise_id": uuid.uuid4()}, "fk_exercise_translations_exercise_id"),
            ):
                with pytest.raises(asyncpg.IntegrityConstraintViolationError) as err:
                    await add(**bad)
                assert err.value.constraint_name == constraint

            row = await conn.fetchrow(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = $1", TABLE)
            assert tuple(row) == (True, False)
            assert await conn.fetchval("SELECT count(*) FROM pg_policies WHERE tablename = $1", TABLE) == 0

            await conn.execute("DELETE FROM exercises WHERE id = $1", exercise)
            assert await conn.fetchval(f"SELECT count(*) FROM {TABLE}") == 0
        finally:
            await conn.close()

        def differences(sync_conn):
            context = MigrationContext.configure(sync_conn, opts={
                "compare_type": True,
                "include_object": lambda obj, name, type_, *_: (
                    name if type_ == "table" else obj.table.name) == TABLE})
            return compare_metadata(context, Base.metadata)

        engine = create_async_engine(url)
        try:
            async with engine.connect() as db:
                assert await db.run_sync(differences) == []
        finally:
            await engine.dispose()
    finally:
        await _drop_db(admin_dsn, name)
