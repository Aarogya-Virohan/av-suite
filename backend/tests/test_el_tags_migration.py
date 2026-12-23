"""Revision eltags20261210: bank vocabulary and tags for every filter group.

- Round trip on a throw-away database built by the real migration chain:
  values active / inactive as the data file says, links added per group,
  Joint/Region left alone where a link exists, Domain and Category untouched,
  a second run adds nothing, downgrade puts the old state back and keeps the
  links a clinic set on its own exercise.
- Small fixture on the test database: exact links, clinic rows untouched.
- No exercises at all: nothing fails, no links.
- app/services/exercise_categories.py VALUES equals the data file VALUES plus
  what revision elnew20261223 adds.
"""

from __future__ import annotations

import importlib.util
import uuid
from collections import Counter

import asyncpg
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import settings
from app.models.clinic import Clinic
from app.models.exercise import Exercise
from app.models.exercise_category import ExerciseCategory, exercise_category_links
from app.services import exercise_categories as cats
from app.services.exercise_categories import category_id
from tests.test_cred_migration import _clinic, _drop_db, _insert, _make_db
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "eltags20261210"
PARENT = "psyscope20261210"

_spec = importlib.util.spec_from_file_location("el_tags_rev", BACKEND_DIR / "alembic/versions/20261210_el_tags.py")
rev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rev)
DATA = rev._data()

GROUPS = rev.GROUPS

CATEGORIES = "SELECT id::text, group_key, name, sort_order, is_active FROM exercise_categories"
LINKS = "SELECT exercise_id::text, category_id::text FROM exercise_category_links"
PER_GROUP = (
    "SELECT c.group_key, count(*) FROM exercise_category_links l "
    "JOIN exercise_categories c ON c.id = l.category_id GROUP BY c.group_key"
)


def _names(group: str) -> list[str]:
    return [name for name, _ in DATA.VALUES[group]]


async def _fetch(dsn: str, sql: str) -> set[tuple]:
    conn = await asyncpg.connect(dsn)
    try:
        return {tuple(r) for r in await conn.fetch(sql)}
    finally:
        await conn.close()


async def _run(url: str, fn) -> dict:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            return await conn.run_sync(fn)
    finally:
        await engine.dispose()


# ------------------------------------------------------------------ data copies


def test_service_values_equal_data_file() -> None:
    assert set(DATA.VALUES) == set(cats.GROUP_KEYS)
    spec = importlib.util.spec_from_file_location("el_new_data", BACKEND_DIR / "alembic/data/el_new_20261223.py")
    new = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(new)
    later = {(g, n) for g, n, _ in new.NEW_VALUES} | set(new.SWITCH_ON)
    for group in cats.GROUP_KEYS:
        assert cats.VALUES[group] == tuple(n for n, _ in new.VALUES[group]), group
        assert tuple(_names(group)) == tuple(n for n in cats.VALUES[group] if (group, n) not in later), group
        assert [order for _, order in DATA.VALUES[group]] == list(range(len(DATA.VALUES[group])))
    assert cats.VALUES["water_property"] == ()
    assert cats.VALUES["age_group"] == ()


def test_frozen_before_list_is_the_seeding_revision() -> None:
    spec = importlib.util.spec_from_file_location(
        "cat_migration", BACKEND_DIR / "alembic/versions/d2f6a8c0e4b1_exercise_categories.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert rev.NAMESPACE == cats.CATEGORY_NAMESPACE == module.NAMESPACE
    assert dict(module.SEED) == rev.BEFORE
    for group in GROUPS:
        gone = set(rev.BEFORE[group]) - set(_names(group))
        assert gone == set(DATA.DEACTIVATE[group]), group


# ------------------------------------------------------------------ real chain


@pytest.mark.asyncio
async def test_round_trip_on_the_migration_chain(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            # A global exercise from ID_LINKS that gets a Joint/Region value
            # from the data file: give it another Joint/Region link first.
            data_region = {ex: value for ex, group, value in DATA.ID_LINKS if group == "joint_region"}
            ids = await conn.fetch("SELECT id::text FROM exercises WHERE id = ANY($1::uuid[])", list(data_region))
            linked = ids[0][0]
            other = "Total body" if data_region[linked] != "Total body" else "Knee"
            await conn.execute(
                "DELETE FROM exercise_category_links l USING exercise_categories c "
                "WHERE c.id = l.category_id AND c.group_key = 'joint_region' AND l.exercise_id = $1::uuid",
                linked,
            )
            await conn.execute(
                "INSERT INTO exercise_category_links VALUES ($1::uuid, $2::uuid)",
                linked, str(category_id("joint_region", other)),
            )
            # A clinic's own exercise, tagged by hand with a value that stays
            # and one that is switched off.
            org = uuid.uuid4()
            await _insert(conn, "organizations", {"id": org, "type": "clinic"})
            clinic = await _clinic(conn, org, "TAG")
            own = uuid.uuid4()
            bank_key = DATA.BANK_LINKS[0][0]
            await conn.execute(
                "INSERT INTO exercises (id, clinic_id, title, bank_key, rx_mode, is_free, requires_side) "
                "VALUES ($1, $2, 'Own squat', $3, 'PATIENT', false, false)",
                own, clinic, bank_key,
            )
            own_links = {str(category_id("position", "Standing")), str(category_id("position", "Sitting - chair"))}
            for cid in own_links:
                await conn.execute("INSERT INTO exercise_category_links VALUES ($1, $2::uuid)", own, cid)
            bank_present = {r[0] for r in await conn.fetch(
                "SELECT bank_key FROM exercises WHERE clinic_id IS NULL AND bank_key IS NOT NULL")}
            ids_present = {r[0] for r in await conn.fetch("SELECT id::text FROM exercises")}
            has_region = {r[0] for r in await conn.fetch(
                "SELECT DISTINCT l.exercise_id::text FROM exercise_category_links l "
                "JOIN exercise_categories c ON c.id = l.category_id WHERE c.group_key = 'joint_region'")}
        finally:
            await conn.close()

        categories_before = await _fetch(dsn, CATEGORIES)
        links_before = await _fetch(dsn, LINKS)
        groups_before = dict(await _fetch(dsn, PER_GROUP))

        out = _alembic(url, "upgrade", REVISION)
        assert "el_tags:" in out

        # Values: data file names active with their order, old names inactive.
        cats_after = {(g, n): (s, a) for _, g, n, s, a in await _fetch(dsn, CATEGORIES)}
        for group in GROUPS:
            for name, order in DATA.VALUES[group]:
                assert cats_after[(group, name)] == (order, True), (group, name)
            for name in DATA.DEACTIVATE[group]:
                assert cats_after[(group, name)][1] is False, (group, name)
        assert {r for r in categories_before if r[1] in ("domain", "category")} == {
            r for r in await _fetch(dsn, CATEGORIES) if r[1] in ("domain", "category")
        }
        assert len(await _fetch(dsn, CATEGORIES)) == len(categories_before) + sum(
            1 for g in GROUPS for n in _names(g) if n not in rev.BEFORE[g]
        )

        # Links: exactly what the data file gives for the exercises present.
        expected = Counter()
        for key, group, _ in DATA.BANK_LINKS:
            if key in bank_present:
                expected[group] += 1
        for ex, group, _ in DATA.ID_LINKS:
            if ex in ids_present and not (group == "joint_region" and ex in has_region):
                expected[group] += 1
        groups_after = dict(await _fetch(dsn, PER_GROUP))
        for group in GROUPS + ("domain", "category"):
            assert groups_after.get(group, 0) - groups_before.get(group, 0) == expected.get(group, 0), group
        assert expected["position"] > 1000 and expected["joint_region"] > 400

        links_after = await _fetch(dsn, LINKS)
        assert links_before <= links_after
        region_of_linked = {
            c for e, c in links_after if e == linked
        } & {str(category_id("joint_region", n)) for n in _names("joint_region")}
        assert region_of_linked == {str(category_id("joint_region", other))}
        # The clinic's own exercise shares a bank_key but gets nothing.
        assert {c for e, c in links_after if e == str(own)} == own_links

        # Second run adds and changes nothing.
        again = await _run(url, rev.apply)
        assert all(v["links_added"] == 0 for v in again.values())
        assert await _fetch(dsn, LINKS) == links_after
        assert {(g, n): (s, a) for _, g, n, s, a in await _fetch(dsn, CATEGORIES)} == cats_after

        # Downgrade: everything as before, clinic hand links kept.
        _alembic(url, "downgrade", PARENT)
        links_down = await _fetch(dsn, LINKS)
        assert links_down == links_before
        assert {c for e, c in links_down if e == str(own)} == own_links
        cats_down = await _fetch(dsn, CATEGORIES)
        old = {r for r in cats_down if r[1] in GROUPS and r[2] in rev.BEFORE[r[1]]}
        assert old == {r for r in categories_before if r[1] in GROUPS}
        new_only = cats_down - categories_before
        assert new_only and all(r[4] is False for r in new_only)
        active = {(r[1], r[2]) for r in cats_down if r[4] and r[1] in GROUPS}
        assert active == {(g, n) for g in GROUPS for n in rev.BEFORE[g]}

        _alembic(url, "upgrade", REVISION)
        assert await _fetch(dsn, LINKS) == links_after
    finally:
        await _drop_db(admin_dsn, name)


# ------------------------------------------------------------------ small fixture


async def _seed_before(db: AsyncSession) -> None:
    """The category table as it is before this revision (all old names active)."""
    await db.execute(delete(exercise_category_links))
    await db.execute(delete(ExerciseCategory))
    db.add_all(
        ExerciseCategory(id=category_id(g, n), group_key=g, name=n, sort_order=i, is_active=True)
        for g in GROUPS
        for i, n in enumerate(rev.BEFORE[g])
    )
    await db.commit()


async def _apply(db: AsyncSession) -> dict:
    return await db.run_sync(lambda session: rev.apply(session.connection()))


async def _pairs(db: AsyncSession) -> set[tuple[uuid.UUID, uuid.UUID]]:
    rows = await db.execute(select(exercise_category_links.c.exercise_id, exercise_category_links.c.category_id))
    return set(rows.all())


@pytest.mark.asyncio
async def test_small_fixture_links(db_session: AsyncSession) -> None:
    await _seed_before(db_session)
    clinic = Clinic(name=f"Tags {uuid.uuid4().hex[:6]}")
    db_session.add(clinic)
    await db_session.flush()

    key = DATA.BANK_LINKS[0][0]
    bank_rows = [(g, v) for k, g, v in DATA.BANK_LINKS if k == key]
    by_id: dict[str, list[tuple[str, str]]] = {}
    for ex, g, v in DATA.ID_LINKS:
        by_id.setdefault(ex, []).append((g, v))
    with_region = next(ex for ex, rows in by_id.items() if any(g == "joint_region" for g, _ in rows))
    plain = next(ex for ex, rows in by_id.items() if ex != with_region and len(rows) > 2)

    bank_ex = Exercise(title="Bank one", bank_key=key, clinic_id=None)
    clinic_copy = Exercise(title="Clinic copy", bank_key=key, clinic_id=clinic.id)
    region_ex = Exercise(id=uuid.UUID(with_region), title="Has region", clinic_id=None)
    plain_ex = Exercise(id=uuid.UUID(plain), title="Plain", clinic_id=None)
    db_session.add_all([bank_ex, clinic_copy, region_ex, plain_ex])
    await db_session.flush()
    knee = category_id("joint_region", "Knee")
    await db_session.execute(exercise_category_links.insert().values(exercise_id=region_ex.id, category_id=knee))
    await db_session.commit()

    result = await _apply(db_session)
    pairs = await _pairs(db_session)
    want = {(bank_ex.id, category_id(g, v)) for g, v in bank_rows}
    want |= {(region_ex.id, category_id(g, v)) for g, v in by_id[with_region] if g != "joint_region"}
    want |= {(region_ex.id, knee)}
    want |= {(plain_ex.id, category_id(g, v)) for g, v in by_id[plain]}
    assert pairs == want
    assert not any(e == clinic_copy.id for e, _ in pairs)
    assert sum(v["links_added"] for v in result.values()) == len(want) - 1

    active = (await db_session.execute(
        select(ExerciseCategory.group_key, ExerciseCategory.name).where(ExerciseCategory.is_active.is_(True))
    )).all()
    assert set(active) == {(g, n) for g in GROUPS for n in _names(g)}
    assert result["water_property"] == {"values_active": 0, "links_added": 0}
    assert result["age_group"] == {"values_active": 0, "links_added": 0}

    again = await _apply(db_session)
    assert all(v["links_added"] == 0 for v in again.values())
    assert await _pairs(db_session) == pairs


@pytest.mark.asyncio
async def test_no_exercises(test_database_url_safety_check):
    """CI also applies every migration to an empty database. Here the
    exercises are removed first, so step c has nothing to link."""
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            await conn.execute("TRUNCATE exercises CASCADE")
        finally:
            await conn.close()
        out = _alembic(url, "upgrade", REVISION)
        assert "el_tags:" in out
        assert await _fetch(dsn, LINKS) == set()
        active = {(g, n) for _, g, n, _, a in await _fetch(dsn, CATEGORIES) if a and g in GROUPS}
        assert active == {(g, n) for g in GROUPS for n in _names(g)}
        again = await _run(url, rev.apply)
        assert all(v["links_added"] == 0 for v in again.values())
        _alembic(url, "downgrade", PARENT)
        _alembic(url, "upgrade", REVISION)
    finally:
        await _drop_db(admin_dsn, name)
