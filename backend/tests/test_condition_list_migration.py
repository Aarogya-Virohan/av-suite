"""Revision condlist20261224: av_conditions and the phases in exercise_templates.

On throw-away databases built by Alembic: up / down / up with a clinic's own
template and an AV template present, the constraints, row level security, and
models = migration.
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
from tests.test_payments_migration import _clinic, _source
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "condlist20261224"
PARENT = "toolprice20261223"
TABLES = ("av_conditions", "exercise_templates", "exercise_template_items")

pytestmark = pytest.mark.asyncio


async def _rows(conn, table):
    return [dict(r) for r in await conn.fetch(f"SELECT * FROM {table} ORDER BY id")]


async def _condition(conn, **over) -> uuid.UUID:
    row = {"id": uuid.uuid4(), "key": f"c-{uuid.uuid4().hex[:8]}", "name": "Frozen shoulder", "version": 1, **over}
    await _insert(conn, "av_conditions", row)
    return row["id"]


async def _phase(conn, condition, order=1, **over) -> uuid.UUID:
    row = {"id": uuid.uuid4(), "condition_id": condition, "phase_order": order, "phase_name": "Early", **over}
    await _insert(conn, "exercise_templates", row)
    return row["id"]


async def test_up_down_up_keeps_the_old_templates():
    script = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))
    assert script.get_revision(REVISION).down_revision == PARENT
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            exercise = await conn.fetchval("SELECT id FROM exercises WHERE clinic_id IS NULL LIMIT 1")
            assert exercise
            own, shared = uuid.uuid4(), uuid.uuid4()
            await _insert(conn, "exercise_templates",
                          {"id": own, "clinic_id": await _clinic(conn), "name": "Knee week 1", "description": "Early"})
            await _insert(conn, "exercise_templates", {"id": shared, "name": "AV set"})
            for template in (own, shared):
                await _insert(conn, "exercise_template_items",
                              {"template_id": template, "exercise_id": exercise, "sets": 3, "note": "Slow"})
            templates = await _rows(conn, "exercise_templates")
            items = await _rows(conn, "exercise_template_items")

            async def unchanged():
                now = await _rows(conn, "exercise_templates")
                assert [{k: r[k] for k in templates[0]} for r in now] == templates
                assert all(v is None for r in now for k, v in r.items() if k not in templates[0])
                assert await _rows(conn, "exercise_template_items") == items

            _alembic(url, "upgrade", REVISION)
            await unchanged()
            assert await conn.fetchval("SELECT count(*) FROM av_conditions") == 0

            phase = await _phase(conn, await _condition(conn))
            await _insert(conn, "exercise_template_items", {"template_id": phase, "exercise_id": exercise})

            _alembic(url, "downgrade", PARENT)
            assert await _rows(conn, "exercise_templates") == templates
            await unchanged()
            assert await conn.fetchval("SELECT to_regclass('av_conditions')") is None

            _alembic(url, "upgrade", REVISION)
            await unchanged()
            assert await conn.fetchval("SELECT count(*) FROM av_conditions") == 0
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


async def test_constraints_rls_and_models():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", REVISION)
        conn = await asyncpg.connect(dsn)
        try:
            clinic = await _clinic(conn)
            condition = await _condition(conn, key="frozen-shoulder")
            await _phase(conn, condition)
            await _phase(conn, condition, 2)
            row_check = "ck_exercise_templates_condition_row"
            for bad, constraint in (
                (lambda: _phase(conn, condition, 2), "uq_exercise_templates_condition_phase"),
                (lambda: _phase(conn, condition, 3, clinic_id=clinic), row_check),
                (lambda: _phase(conn, condition, None), row_check),
                (lambda: _phase(conn, condition, 3, phase_name=None), row_check),
                (lambda: _phase(conn, uuid.uuid4()), "fk_exercise_templates_condition_id"),
                (lambda: _condition(conn, key="frozen-shoulder"), "uq_av_conditions_key"),
                (lambda: _condition(conn, version=0), "ck_av_conditions_version_min"),
            ):
                with pytest.raises(asyncpg.IntegrityConstraintViolationError) as err:
                    await bad()
                assert err.value.constraint_name == constraint

            row = await conn.fetchrow(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'av_conditions'")
            assert tuple(row) == (True, False)
            assert await conn.fetchval(
                "SELECT count(*) FROM pg_policies WHERE tablename = 'av_conditions'") == 0

            await conn.execute("DELETE FROM av_conditions")
            assert await conn.fetchval("SELECT count(*) FROM exercise_templates") == 0
        finally:
            await conn.close()

        def differences(sync_conn):
            context = MigrationContext.configure(sync_conn, opts={
                "compare_type": True,
                "include_object": lambda obj, name, type_, *_: (
                    name if type_ == "table" else obj.table.name) in TABLES})
            return compare_metadata(context, Base.metadata)

        engine = create_async_engine(url)
        try:
            async with engine.connect() as db:
                assert await db.run_sync(differences) == []
        finally:
            await engine.dispose()
    finally:
        await _drop_db(admin_dsn, name)
