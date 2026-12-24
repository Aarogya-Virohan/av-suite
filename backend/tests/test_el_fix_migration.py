"""Revision elfix20261224: 32 more library exercises, 19 texts, one bank id (EL-D-022).

- The frozen file: counts, fixed ids, existing values only, no aim on the
  reflex activities.
- On the real migration chain (the full library): up, down and up again, also
  with a prescription that uses a new exercise; every older row unchanged.
- An exercise that is already there under another id stops the migration.
- A clinic's own exercise with the same title is not touched.
- Texts: the old text is the one of a fresh database; one changed by hand stays.
- Bank id STR-LUM-00564-v1 moves to "Modified side plank"; nothing else on the
  two rows changes, nor a prescription with "Side plank".
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import uuid
from collections import Counter

import asyncpg
import pytest

from app.core.config import settings
from app.services import exercise_categories as cats
from app.services import exercise_structure as st
from app.services.exercise_categories import category_id
from tests.test_cred_migration import _clinic, _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_el_new_migration import DATA as EL_NEW
from tests.test_el_new_migration import LINKS, _fetch, _run, _snapshot
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "elfix20261224"
PARENT = "condlist20261224"

_spec = importlib.util.spec_from_file_location("el_fix_rev", BACKEND_DIR / "alembic/versions/20261224_el_fix.py")
rev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rev)
DATA = rev._data()
IDS = [row[0] for row in DATA.EXERCISES]
ID_OF = {row[1]: row[0] for row in DATA.EXERCISES}
REFLEX = {f"NMC-WBD-0{n}-v1" for n in range(1744, 1756)}
TEXTS = rev._data("el_fix_texts_20261224").TEXTS
# Onkar, 25 Dec 2026: the asked wording has 31 words and stays as asked.
OVER_30_WORDS = {"NMC-SHO-00806-v1": 31}
LEFT = "SELECT id::text, rx_mode FROM exercises WHERE id = ANY($1::uuid[])"


@pytest.fixture
async def chain_db(test_database_url_safety_check):
    """A throw-away database with the whole library, one revision before."""
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        yield url, dsn
    finally:
        await _drop_db(admin_dsn, name)


async def _library(dsn: str) -> list[set[tuple]]:
    """The whole library without the two time stamps, which every write moves."""
    exercises = "SELECT (to_jsonb(e) - 'updated_at' - 'created_at')::text FROM exercises e"
    return [await _fetch(dsn, exercises), *(await _snapshot(dsn))[1:]]


def _diff(old: dict, new: dict) -> dict:
    return {k: v for k, v in new.items() if old[k] != v}


async def _with_conn(dsn: str, fn):
    conn = await asyncpg.connect(dsn)
    try:
        return await fn(conn)
    finally:
        await conn.close()


async def _new_clinic(conn, code: str) -> uuid.UUID:
    org = uuid.uuid4()
    await _insert(conn, "organizations", {"id": org, "type": "clinic"})
    return await _clinic(conn, org, code)


async def _prescribe(conn, clinic: uuid.UUID, exercise: str) -> None:
    user, patient, rx = (uuid.uuid4() for _ in range(3))
    await _insert(conn, "users", {"id": user, "clinic_id": clinic, "email": f"{user.hex[:8]}@avtest.com"})
    await _insert(conn, "patients", {"id": patient, "clinic_id": clinic})
    await _insert(conn, "prescriptions", {"id": rx, "clinic_id": clinic, "patient_id": patient, "physio_id": user})
    await _insert(conn, "prescription_items", {"prescription_id": rx, "exercise_id": uuid.UUID(exercise)})


# ------------------------------------------------------------------ frozen data


def test_frozen_rows() -> None:
    assert len(DATA.EXERCISES) == len(set(IDS)) == len(ID_OF) == 32
    assert Counter(row[5] for row in DATA.EXERCISES) == {"BLOCKED": 20, "CAREGIVER": 4, "PATIENT": 8}
    assert not set(ID_OF) & {row[1] for row in EL_NEW.EXERCISES}
    mode = {row[1]: row[5] for row in DATA.EXERCISES}
    therapist_only = REFLEX | {f"NMC-WBD-0{n}-v1" for n in range(1710, 1714)}
    therapist_only |= {"FUN-WBD-01769-v1", "RES-THO-01942-v1", "MAN-THO-01949-v1", "MAN-ANK-02071-v1"}
    assert {k for k, m in mode.items() if m == "BLOCKED"} == therapist_only
    bodies = {row[4] for row in EL_NEW.EXERCISES}
    for ex_id, key, title, text, body, _mode in DATA.EXERCISES:
        assert ex_id == str(uuid.uuid5(cats.CATEGORY_NAMESPACE, f"exercise:{key}"))
        assert title == " ".join(title.split()) and len(title) <= 255 and len(key) <= 32
        assert 0 < len(text.split()) <= 30, key
        assert body in bodies, key


def test_frozen_links_use_existing_values() -> None:
    assert len(DATA.LINKS) == len(set(DATA.LINKS)) == 284
    parent = {c: d for d, cs in st.DOMAINS for c in cs}
    domain = {k: n for k, g, n in DATA.LINKS if g == "domain"}
    for key, group, name in DATA.LINKS:
        assert key in ID_OF
        if group == "category":
            assert parent[name] == domain[key], key
        elif group != "domain":
            assert name in cats.VALUES[group], (key, group, name)
    for group in ("domain", "category", "position", "difficulty", "assistance"):
        assert Counter(k for k, g, _ in DATA.LINKS if g == group) == dict.fromkeys(ID_OF, 1), group
    assistance = {"BLOCKED": "Therapist-applied", "CAREGIVER": "Assisted", "PATIENT": "Independent"}
    assert {k: n for k, g, n in DATA.LINKS if g == "assistance"} == {r[1]: assistance[r[5]] for r in DATA.EXERCISES}


def test_reflex_activities_carry_no_aim() -> None:
    """No treatment claim: these 12, and only these, have no objective."""
    assert set(ID_OF) - {k for k, g, _ in DATA.LINKS if g == "objective"} == REFLEX


def test_frozen_texts() -> None:
    assert len(TEXTS) == len({t[0] for t in TEXTS}) == len({t[1] for t in TEXTS}) == 19
    for _id, key, before, after in TEXTS:
        assert before != after and after == " ".join(after.split()), key
        assert len(after.split()) <= OVER_30_WORDS.get(key, 30), key


# ------------------------------------------------------------------ real chain


@pytest.mark.asyncio
async def test_round_trip(chain_db) -> None:
    url, dsn = chain_db
    ex_before, links_before, cats_before = before = await _library(dsn)

    out = _alembic(url, "upgrade", REVISION)
    assert '"exercises_added": 32' in out and '"links_added": 284' in out
    assert '"texts_changed": 19' in out and '"texts_left_alone": []' in out and '"bank_key_moved": true' in out
    ex_after, links_after, cats_after = after = await _library(dsn)

    # Of the older rows only the 19 texts and the bank id of the two planks change.
    old, new = ({e["id"]: e for e in map(json.loads, (r[0] for r in rows))} for rows in (ex_before, ex_after))
    assert set(new) - set(old) == set(IDS) and set(old) < set(new)
    expected = {ex_id: {"description": text} for ex_id, _key, _before, text in TEXTS}
    expected |= {rev.SIDE_PLANK: {"bank_key": None}, rev.MODIFIED_SIDE_PLANK: {"bank_key": rev.MOVED_KEY}}
    assert {i: _diff(old[i], new[i]) for i in old if old[i] != new[i]} == expected
    assert cats_after == cats_before
    assert links_before < links_after
    assert links_after - links_before == {(ID_OF[k], str(category_id(g, n))) for k, g, n in DATA.LINKS}
    rows = await _fetch(
        dsn,
        "SELECT id::text, bank_key, title, description, body_part, rx_mode FROM exercises WHERE id = ANY($1::uuid[]) "
        "AND clinic_id IS NULL AND is_free AND video_url IS NULL AND NOT requires_side",
        IDS,
    )
    assert rows == set(DATA.EXERCISES)

    # A second run changes nothing.
    again = await _run(url, rev.apply)
    assert again.pop("texts_left_alone") == [t[1] for t in TEXTS]
    assert not any(again.values()), again
    assert await _library(dsn) == after

    _alembic(url, "downgrade", PARENT)
    assert await _library(dsn) == before
    _alembic(url, "upgrade", REVISION)
    assert await _library(dsn) == after


@pytest.mark.asyncio
async def test_a_prescribed_new_exercise_survives_the_round_trip(chain_db) -> None:
    url, dsn = chain_db
    links_before = await _fetch(dsn, LINKS)
    _alembic(url, "upgrade", REVISION)
    used, by_hand = ID_OF["MBP-WBD-02095-v1"], ID_OF["AER-WBD-02057-v1"]

    async def seed(conn):
        await _prescribe(conn, await _new_clinic(conn, "FIX"), used)
        # Hidden by hand after the upgrade: a second run leaves it.
        await conn.execute("UPDATE exercises SET rx_mode = 'HIDDEN' WHERE id = $1::uuid", by_hand)

    await _with_conn(dsn, seed)
    assert (await _run(url, rev.apply))["exercises_restored"] == 0

    out = _alembic(url, "downgrade", PARENT)
    assert '"exercises_deleted": 31' in out and '"exercises_hidden": 1' in out
    assert await _fetch(dsn, LEFT, IDS) == {(used, "HIDDEN")}
    assert await _fetch(dsn, "SELECT exercise_id::text FROM prescription_items") == {(used,)}
    assert await _fetch(dsn, LINKS) == links_before

    out = _alembic(url, "upgrade", REVISION)
    assert '"exercises_added": 31' in out and '"exercises_restored": 1' in out
    assert await _fetch(dsn, LEFT, IDS) == {(r[0], r[5]) for r in DATA.EXERCISES}
    assert len(await _fetch(dsn, LINKS)) == len(links_before) + len(DATA.LINKS)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["bank_key", "title", "id"])
async def test_conflict_stops_and_leaves_nothing(chain_db, kind) -> None:
    url, dsn = chain_db
    ex_id, key, title = DATA.EXERCISES[10][:3]
    row = {
        "bank_key": (uuid.uuid4(), "Something else", key),
        "title": (uuid.uuid4(), f"  {title.upper().replace(' ', '  ', 1)} ", None),
        "id": (uuid.UUID(ex_id), "Something else", "OTHER-KEY"),
    }[kind]
    await _with_conn(dsn, lambda conn: conn.execute(
        "INSERT INTO exercises (id, clinic_id, title, bank_key, is_free) VALUES ($1, NULL, $2, $3, true)", *row
    ))
    before = await _snapshot(dsn)
    with pytest.raises(subprocess.CalledProcessError) as err:
        _alembic(url, "upgrade", REVISION)
    assert "Nothing was changed" in err.value.stderr
    assert key in err.value.stderr and str(row[0]) in err.value.stderr
    assert await _snapshot(dsn) == before
    assert await _fetch(dsn, "SELECT version_num FROM alembic_version") == {(PARENT,)}


@pytest.mark.asyncio
async def test_a_clinics_own_exercise_with_the_same_title_is_untouched(chain_db) -> None:
    url, dsn = chain_db
    own = uuid.uuid4()

    async def seed(conn):
        await conn.execute(
            "INSERT INTO exercises (id, clinic_id, title, description, is_free) VALUES ($1, $2, $3, 'Ours', false)",
            own, await _new_clinic(conn, "OWN"), DATA.EXERCISES[5][2],
        )

    await _with_conn(dsn, seed)
    row = "SELECT to_jsonb(e)::text FROM exercises e WHERE clinic_id IS NOT NULL"
    before = await _fetch(dsn, row)
    assert '"exercises_added": 32' in _alembic(url, "upgrade", REVISION)
    assert await _fetch(dsn, row) == before
    _alembic(url, "downgrade", PARENT)
    assert await _fetch(dsn, row) == before


@pytest.mark.asyncio
async def test_a_text_changed_by_hand_and_a_side_plank_prescription_stay(chain_db) -> None:
    url, dsn = chain_db
    by_hand, later = TEXTS[5], TEXTS[7]
    text_of = "SELECT description FROM exercises WHERE id = $1::uuid"
    rx = "SELECT to_jsonb(i)::text FROM prescription_items i"
    set_text = "UPDATE exercises SET description = $2 WHERE id = $1::uuid"

    async def seed(conn):
        clinic = await _new_clinic(conn, "TXT")
        await _prescribe(conn, clinic, rev.SIDE_PLANK)
        await conn.execute(set_text, by_hand[0], "Our own words.")
        # A clinic's own exercise with the title, bank id and old text of a corrected row.
        await conn.execute(
            "INSERT INTO exercises (id, clinic_id, title, description, bank_key, is_free) "
            "SELECT gen_random_uuid(), $2, title, description, bank_key, false FROM exercises WHERE id = $1::uuid",
            later[0], clinic,
        )

    await _with_conn(dsn, seed)
    rx_before = await _fetch(dsn, rx)
    own = "SELECT to_jsonb(e)::text FROM exercises e WHERE clinic_id IS NOT NULL"
    own_before = await _fetch(dsn, own)
    assert len(rx_before) == len(own_before) == 1

    out = _alembic(url, "upgrade", REVISION)
    assert '"texts_changed": 18' in out and f'"texts_left_alone": ["{by_hand[1]}"]' in out
    assert await _fetch(dsn, text_of, by_hand[0]) == {("Our own words.",)}
    assert await _fetch(dsn, rx) == rx_before
    assert await _fetch(dsn, own) == own_before

    # Changed by hand after the upgrade: the downgrade leaves it too.
    await _with_conn(dsn, lambda conn: conn.execute(set_text, later[0], "Changed later."))
    out = _alembic(url, "downgrade", PARENT)
    assert '"texts_restored": 17' in out and '"bank_key_moved_back": true' in out
    assert await _fetch(dsn, text_of, by_hand[0]) == {("Our own words.",)}
    assert await _fetch(dsn, text_of, later[0]) == {("Changed later.",)}
    assert await _fetch(dsn, rx) == rx_before
    assert await _fetch(dsn, own) == own_before


@pytest.mark.asyncio
async def test_another_bank_id_on_the_modified_side_plank_stops(chain_db) -> None:
    url, dsn = chain_db
    await _with_conn(dsn, lambda conn: conn.execute(
        "UPDATE exercises SET bank_key = 'OTHER-KEY' WHERE id = $1::uuid", rev.MODIFIED_SIDE_PLANK
    ))
    before = await _snapshot(dsn)
    with pytest.raises(subprocess.CalledProcessError) as err:
        _alembic(url, "upgrade", REVISION)
    assert "OTHER-KEY" in err.value.stderr and "Nothing was changed" in err.value.stderr
    assert await _snapshot(dsn) == before
    assert await _fetch(dsn, "SELECT version_num FROM alembic_version") == {(PARENT,)}
