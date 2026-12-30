"""BT-B5: stored answers can hold patient data. The running server deletes them after a
day by itself, without a cron job and without getting in the way of a save."""

import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, text

import app.main as main
from app.main import app
from app.middleware import save_once
from app.models import SaveOnceKey

# The fixtures are the ones of the save tests: the app with one session per request.
from tests.test_fix_save_once import API, api, crew, db, keyed, person, sign_in  # noqa: F401


@pytest.fixture
def quick(monkeypatch, sessionmaker):
    """The server's own task, without its waiting times, on the test database."""
    monkeypatch.setattr(save_once, "CLEAN_FIRST", (0.0, 0.0))
    monkeypatch.setattr(save_once, "CLEAN_EVERY", 0.05)
    monkeypatch.setattr(main, "AsyncSessionLocal", sessionmaker)


async def add_keys(db, count, hours):  # noqa: F811
    made = datetime.now(timezone.utc) - timedelta(hours=hours)
    ids = [uuid.uuid4().hex * 2 for _ in range(count)]
    db.add_all([SaveOnceKey(id=i, attempt=uuid.uuid4(), answer='{"name":"Asha"}', created_at=made) for i in ids])
    await db.commit()
    return ids


async def left(db, ids):  # noqa: F811
    await db.rollback()
    return await db.scalar(select(func.count()).select_from(SaveOnceKey).where(SaveOnceKey.id.in_(ids)))


async def until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while not await check():
        assert time.monotonic() < end, "did not happen in time"
        await asyncio.sleep(0.02)


async def test_the_running_server_deletes_old_keys_and_keeps_fresh_ones(quick, db):  # noqa: F811
    old, fresh = await add_keys(db, 3, 24.1), await add_keys(db, 3, 23.5)
    async with app.router.lifespan_context(app):

        async def gone():
            return await left(db, old) == 0

        await until(gone)
        # Nobody saves anything; a key that gets old later is found by a later round.
        old = await add_keys(db, 1, 30)
        await until(gone)
    assert await left(db, fresh) == 3


async def test_more_than_one_batch(db, sessionmaker, monkeypatch):  # noqa: F811
    monkeypatch.setattr(save_once, "CLEAN_BATCH", 4)
    await save_once.delete_old_keys(sessionmaker, apply=True)
    ids = await add_keys(db, 10, 25)
    assert await save_once.delete_old_keys(sessionmaker, apply=True) == 10
    assert await left(db, ids) == 0


async def test_two_cleaners_at_the_same_moment(db, sessionmaker, monkeypatch):  # noqa: F811
    monkeypatch.setattr(save_once, "CLEAN_BATCH", 20)
    await save_once.delete_old_keys(sessionmaker, apply=True)
    ids = await add_keys(db, 600, 25)
    counts = await asyncio.gather(*(save_once.delete_old_keys(sessionmaker, apply=True) for _ in range(2)))
    # A cleaner may stop early when the rest is in the other one's hands; nothing is counted twice.
    assert sum(counts) + await left(db, ids) == 600
    await save_once.delete_old_keys(sessionmaker, apply=True)
    assert await left(db, ids) == 0


async def test_a_cleaner_does_not_wait_for_a_locked_row(db, sessionmaker):  # noqa: F811
    held, free = await add_keys(db, 1, 25), await add_keys(db, 1, 25)
    async with sessionmaker() as other:
        await other.execute(select(SaveOnceKey.id).where(SaveOnceKey.id.in_(held)).with_for_update())
        await asyncio.wait_for(save_once.delete_old_keys(sessionmaker, apply=True), 2)
        assert (await left(db, held), await left(db, free)) == (1, 0)
        await other.rollback()
    await save_once.delete_old_keys(sessionmaker, apply=True)
    assert await left(db, held) == 0


async def test_table_missing_the_server_starts_and_saves(quick, api, db, caplog):  # noqa: F811
    await db.execute(text("ALTER TABLE save_once_keys RENAME TO save_once_keys_away"))
    await db.commit()
    away = True
    try:
        with caplog.at_level(logging.WARNING, logger=save_once.__name__):
            async with app.router.lifespan_context(app):

                async def complained():
                    return any("could not be deleted" in r.getMessage() for r in caplog.records)

                await until(complained)
                r = await api.post(f"{API}/patients", json=person("No Table"), headers=keyed(await sign_in(api)))
                assert r.status_code == 201
                # The table arrives: the same task goes on with it.
                await db.execute(text("ALTER TABLE save_once_keys_away RENAME TO save_once_keys"))
                await db.commit()
                away = False
                old = await add_keys(db, 1, 25)

                async def gone():
                    return await left(db, old) == 0

                await until(gone)
    finally:
        if away:
            await db.rollback()
            await db.execute(text("ALTER TABLE save_once_keys_away RENAME TO save_once_keys"))
            await db.commit()


async def test_an_error_in_one_round_does_not_end_the_task(quick, monkeypatch, caplog):
    rounds = []

    async def fails_twice(sessionmaker, *, apply):
        rounds.append(apply)
        if len(rounds) == 1:
            raise RuntimeError("patient Asha 9812345678")
        if len(rounds) == 2:
            raise ConnectionRefusedError("db.internal")
        return 0

    monkeypatch.setattr(save_once, "delete_old_keys", fails_twice)
    with caplog.at_level(logging.WARNING, logger=save_once.__name__):
        async with app.router.lifespan_context(app):

            async def went_on():
                return len(rounds) >= 4

            await until(went_on)
    lines = [r for r in caplog.records if r.name == save_once.__name__]
    assert [r.getMessage() for r in lines] == [
        "Old save keys could not be deleted (RuntimeError); trying again later",
        "Old save keys could not be deleted (ConnectionRefusedError); trying again later",
    ]
    assert not any(r.exc_info for r in lines)


async def test_shutdown_is_quick_even_when_the_database_hangs(quick, db, sessionmaker):  # noqa: F811
    async with sessionmaker() as other:
        await other.execute(text("LOCK TABLE save_once_keys IN ACCESS EXCLUSIVE MODE"))
        async with app.router.lifespan_context(app):
            await asyncio.sleep(0.3)  # the delete waits for the table now
            started = time.monotonic()
        assert time.monotonic() - started < 2
        await other.rollback()
    assert not [t for t in asyncio.all_tasks() if t.get_name() == "save-once-clean-up"]


async def test_a_hanging_database_gives_the_connection_back(db, sessionmaker, monkeypatch):  # noqa: F811
    monkeypatch.setattr(save_once, "CLEAN_TIMEOUT", 0.3)
    async with sessionmaker() as other:
        await other.execute(text("LOCK TABLE save_once_keys IN ACCESS EXCLUSIVE MODE"))
        with pytest.raises(TimeoutError):
            await save_once.delete_old_keys(sessionmaker, apply=True)
        await other.rollback()
    assert await save_once.delete_old_keys(sessionmaker, apply=True) >= 0


async def test_it_does_not_run_by_itself_in_the_test_suite(api):  # noqa: F811
    """The task belongs to the server's lifespan, which the test clients do not start."""
    await api.get("/health")
    assert not [t for t in asyncio.all_tasks() if t.get_name() == "save-once-clean-up"]


def test_the_first_round_is_not_part_of_the_start():
    assert 0 < save_once.CLEAN_FIRST[0] < save_once.CLEAN_FIRST[1] <= 60
    assert save_once.CLEAN_EVERY == 3600
