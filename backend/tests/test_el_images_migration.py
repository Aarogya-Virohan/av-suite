"""Migration elimg20261203: exercise_images, 5 exercises hidden, 5 renamed.
Runs on a throw-away database: upgrade, downgrade, upgrade."""

from __future__ import annotations

import importlib.util

import asyncpg
import pytest

from app.core.config import settings
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "elimg20261203"
PARENT = "cred20261201"

_spec = importlib.util.spec_from_file_location("el_images_rev", BACKEND_DIR / "alembic/versions/20261203_el_images.py")
rev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rev)

SNAPSHOT = "SELECT id::text, title, description, rx_mode, video_url FROM exercises WHERE clinic_id IS NULL ORDER BY id"


async def _rows(dsn):
    conn = await asyncpg.connect(dsn)
    try:
        return {r["id"]: tuple(r)[1:] for r in await conn.fetch(SNAPSHOT)}
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_round_trip_changes_exactly_ten_rows(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        before = await _rows(dsn)
        # The guards match real rows with exactly these titles and texts.
        for i, title in rev.HIDE:
            assert before[i][0] == title and before[i][2] == "PATIENT"
        for i, old, _new, old_desc, new_desc in rev.RENAME:
            assert before[i][:3] == (old, old_desc, "PATIENT")
            assert len(new_desc.split()) <= 30 and "prescribed" not in new_desc.lower()

        _alembic(url, "upgrade", REVISION)
        after = await _rows(dsn)
        changed = {i for i in before if before[i] != after[i]}
        assert changed == {i for i, _ in rev.HIDE} | {r[0] for r in rev.RENAME}
        assert all(after[i][2] == "HIDDEN" for i, _ in rev.HIDE)
        for i, _old, new, _od, new_desc in rev.RENAME:
            assert after[i][:3] == (new, new_desc, "PATIENT")
        titles = [r[0].strip().lower() for r in after.values()]
        assert len(titles) == len(set(titles))
        conn = await asyncpg.connect(dsn)
        try:
            ex = rev.RENAME[0][0]
            insert = "INSERT INTO exercise_images (exercise_id, gender, storage_path) VALUES ($1::uuid, $2, 'p')"
            await conn.execute(insert, ex, "male")
            with pytest.raises(asyncpg.UniqueViolationError):
                await conn.execute(insert, ex, "male")
            with pytest.raises(asyncpg.CheckViolationError):
                await conn.execute(insert, ex, "other")
        finally:
            await conn.close()

        _alembic(url, "downgrade", PARENT)
        assert await _rows(dsn) == before
        _alembic(url, "upgrade", REVISION)
        assert await _rows(dsn) == after
    finally:
        await _drop_db(admin_dsn, name)


@pytest.mark.asyncio
async def test_a_hand_edited_row_is_left_alone(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        renamed_by_hand, text_by_hand = rev.RENAME[0][0], rev.RENAME[1][0]
        conn = await asyncpg.connect(dsn)
        try:
            await conn.execute("UPDATE exercises SET title = 'Mine' WHERE id = $1::uuid", renamed_by_hand)
            await conn.execute("UPDATE exercises SET description = 'My text' WHERE id = $1::uuid", text_by_hand)
        finally:
            await conn.close()
        _alembic(url, "upgrade", REVISION)
        after = await _rows(dsn)
        assert after[renamed_by_hand][0] == "Mine"
        assert after[text_by_hand][:2] == (rev.RENAME[1][2], "My text")
    finally:
        await _drop_db(admin_dsn, name)
