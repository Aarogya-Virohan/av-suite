"""Revision elhide20261214: hide two wrong "(supported)" rows (AV-EX-0671, AV-EX-0672).

- Upgrade sets rx_mode HIDDEN on those two global rows only; the other three
  "(supported)" rows (0777, 0858, 1244) stay visible. Downgrade puts them back.
- If a prescription or a template uses one of the two rows, upgrade stops
  with an error and changes nothing.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.core.config import settings
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import _alembic

REVISION = "elhide20261214"
PARENT = "eltags20261210"

HIDE = ("AV-EX-0671", "AV-EX-0672")
KEEP = ("AV-EX-0777", "AV-EX-0858", "AV-EX-1244")


def _modes_sql() -> str:
    values = ", ".join(f"('{n}')" for n in HIDE + KEEP)
    return (
        "SELECT v.n, e.rx_mode FROM (VALUES " + values + ") AS v(n) "
        "JOIN exercises e ON e.id = md5(v.n)::uuid AND e.clinic_id IS NULL"
    )


async def _modes(dsn: str) -> dict[str, str]:
    conn = await asyncpg.connect(dsn)
    try:
        return {r[0]: r[1] for r in await conn.fetch(_modes_sql())}
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_hides_two_rows_keeps_three_and_round_trips(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        before = await _modes(dsn)
        assert set(before) == set(HIDE + KEEP)
        assert all(mode == "PATIENT" for mode in before.values())

        _alembic(url, "upgrade", REVISION)
        after = await _modes(dsn)
        assert {n: after[n] for n in HIDE} == {n: "HIDDEN" for n in HIDE}
        assert {n: after[n] for n in KEEP} == {n: before[n] for n in KEEP}

        _alembic(url, "downgrade", PARENT)
        assert await _modes(dsn) == before

        _alembic(url, "upgrade", REVISION)
        assert await _modes(dsn) == after
    finally:
        await _drop_db(admin_dsn, name)


@pytest.mark.asyncio
async def test_other_rows_are_untouched(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            snap = "SELECT id::text, rx_mode FROM exercises WHERE id NOT IN (md5('AV-EX-0671')::uuid, md5('AV-EX-0672')::uuid)"
            before = {tuple(r) for r in await conn.fetch(snap)}
            await conn.close()
            _alembic(url, "upgrade", REVISION)
            conn = await asyncpg.connect(dsn)
            assert {tuple(r) for r in await conn.fetch(snap)} == before
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)


@pytest.mark.asyncio
@pytest.mark.parametrize("exercise", HIDE)
async def test_stops_when_a_template_uses_the_row(test_database_url_safety_check, exercise):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            tid = await conn.fetchval(
                "INSERT INTO exercise_templates (id, name, created_at, updated_at) "
                "VALUES (gen_random_uuid(), 'Shoulder set', now(), now()) RETURNING id"
            )
            await _insert(
                conn,
                "exercise_template_items",
                {"template_id": tid, "exercise_id": await conn.fetchval("SELECT md5($1)::uuid", exercise)},
            )
        finally:
            await conn.close()
        with pytest.raises(Exception) as err:
            _alembic(url, "upgrade", REVISION)
        assert "elhide20261214" in str(getattr(err.value, "stderr", "")) + str(err.value)
        assert all(mode == "PATIENT" for mode in (await _modes(dsn)).values())
    finally:
        await _drop_db(admin_dsn, name)
