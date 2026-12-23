"""Revision elnew20261223: 538 new library exercises, 9 categories, 4 values, Toys on.

- The frozen file: counts, fixed ids, links, descriptions, no movement by guess.
- On the real migration chain (the full library): counts per group, every older
  exercise, link and value unchanged, a second run changes nothing, down and up.
- Downgrade with new exercises in a prescription, a template and a clinic
  photo: those stay as HIDDEN, the rest goes; the next upgrade brings them back.
- An exercise that is already there under another id stops the migration and
  nothing is written.
- Through the API: each new category sits under its domain, every new value
  returns the rows of the sheet, search finds a new title.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import uuid
from collections import Counter

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.services import exercise_categories as cats
from app.services import exercise_structure as st
from app.services.exercise_categories import category_id
from tests.test_cred_migration import _clinic, _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "elnew20261223"
PARENT = "mktstore20261223"
API = settings.API_V1_PREFIX

_spec = importlib.util.spec_from_file_location("el_new_rev", BACKEND_DIR / "alembic/versions/20261223_el_new.py")
rev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rev)
DATA = rev._data()
IDS = [row[0] for row in DATA.EXERCISES]
ID_OF = {row[1]: row[0] for row in DATA.EXERCISES}

# Rows of the sheet per new value.
NEW_CATEGORY_ROWS = {
    "Injury-prevention warm-ups": ("Functional, Gait & ADL", 15),
    "Paediatric condition-specific": ("Functional, Gait & ADL", 32),
    "Paediatric handling & positioning": ("Functional, Gait & ADL", 22),
    "Running retraining": ("Functional, Gait & ADL", 12),
    "Developmental motor skills": ("Neuromuscular Control", 42),
    "Postural reactions": ("Neuromuscular Control", 14),
    "Chest physiotherapy": ("Therapist-applied Techniques", 4),
    "NDT-informed handling": ("Therapist-applied Techniques", 39),
    "Therapist-assisted stretching": ("Therapist-applied Techniques", 17),
}
NEW_VALUE_ROWS = {
    ("position", "Running"): 14,
    ("position", "Held by carer"): 14,
    ("equipment", "Rebounder"): 3,
    ("equipment", "Bolster or wedge"): 10,
    ("equipment", "Toys"): 20,
}
LINKS_PER_GROUP = {
    "domain": 538, "category": 538, "joint_region": 570, "position": 531, "movement": 150, "equipment": 374,
    "difficulty": 538, "specialty": 1078, "objective": 617, "assistance": 538,
}

EXERCISES = "SELECT to_jsonb(e)::text FROM exercises e"
LINKS = "SELECT exercise_id::text, category_id::text FROM exercise_category_links"
CATEGORIES = "SELECT id::text, group_key, name, sort_order, is_active FROM exercise_categories"
SNAPSHOT = (EXERCISES, LINKS, CATEGORIES)


async def _fetch(dsn: str, sql: str, *args) -> set[tuple]:
    conn = await asyncpg.connect(dsn)
    try:
        return {tuple(r) for r in await conn.fetch(sql, *args)}
    finally:
        await conn.close()


async def _snapshot(dsn: str) -> list[set[tuple]]:
    return [await _fetch(dsn, sql) for sql in SNAPSHOT]


async def _run(url: str, fn) -> dict:
    engine = create_async_engine(url)
    try:
        async with engine.begin() as conn:
            return await conn.run_sync(fn)
    finally:
        await engine.dispose()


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


# ------------------------------------------------------------------ frozen data


def test_frozen_rows() -> None:
    assert len(DATA.EXERCISES) == len(set(IDS)) == len(ID_OF) == 538
    assert Counter(row[5] for row in DATA.EXERCISES) == {"PATIENT": 274, "CAREGIVER": 111, "BLOCKED": 153}
    november = {
        "Shoulder", "Whole body", "Hip", "Balance & Gait", "Knee", "Hand", "Lower Back", "Ankle & Foot", "Neck",
        "Thoracic", "Pelvis", "Respiratory", "Elbow", "Cardiopulmonary", "Vestibular", "Jaw", "Face", "Arms",
    }
    for ex_id, key, title, text, body, _mode in DATA.EXERCISES:
        assert ex_id == str(uuid.uuid5(cats.CATEGORY_NAMESPACE, f"exercise:{key}"))
        assert title == " ".join(title.split()) and len(title) <= 255 and len(key) <= 32
        assert 0 < len(text.split()) <= 30, key
        assert body in november, key


def test_frozen_links() -> None:
    assert len(DATA.LINKS) == len(set(DATA.LINKS))
    assert Counter(g for _, g, _ in DATA.LINKS) == LINKS_PER_GROUP
    parent = {c: d for d, cs in st.DOMAINS for c in cs}
    domain = {k: n for k, g, n in DATA.LINKS if g == "domain"}
    for key, group, name in DATA.LINKS:
        assert key in ID_OF
        if group == "category":
            assert parent[name] == domain[key], key
        elif group != "domain":
            assert name in cats.VALUES[group], (key, group, name)
    counts = Counter((g, n) for _, g, n in DATA.LINKS)
    assert {n: (parent[n], counts[("category", n)]) for n in NEW_CATEGORY_ROWS} == NEW_CATEGORY_ROWS
    assert {k: counts[k] for k in NEW_VALUE_ROWS} == NEW_VALUE_ROWS


def test_home_descriptions_have_no_dose() -> None:
    """The dose prints in the dose table. A number that stays belongs to the
    technique, the intensity or safety; this is the full list."""
    keep = {
        "AER-PEL-02323-v1", "STR-PEL-02322-v1",  # 12 weeks after birth
        "FUN-PEL-02283-v1", "FUN-PEL-02284-v1",  # 5 quick squeezes, 15 minutes each week
        "FUN-WBD-01741-v1",  # red marks after 20 minutes
        "FUN-WBD-01975-v1", "MOB-SHO-02152-v1",  # degrees
        "FUN-WBD-01976-v1", "FUN-WBD-01979-v1", "FUN-WBD-01987-v1",  # percent, metres
        "NMC-LUM-02000-v1", "MOB-HIP-02250-v1",  # clock hours; figure-4 stretch
        # 5 second push in contract-relax
        "MOB-ANK-02244-v1", "MOB-CER-02248-v1", "MOB-HIP-02245-v1", "MOB-HIP-02247-v1", "MOB-KNE-02243-v1",
        "MOB-KNE-02249-v1", "MOB-SHO-02246-v1",
    }
    found = set()
    for _id, key, _title, text, _body, mode in DATA.EXERCISES:
        if mode == "BLOCKED":
            continue
        assert "prescribed" not in text.lower() and "the therapist" not in text.lower(), key
        if re.search(r"(?<![A-Za-z])\d", text):
            found.add(key)
    assert found == keep


def test_movement_only_from_the_title_rules() -> None:
    movement = {(k, n) for k, g, n in DATA.LINKS if g == "movement"}
    assert len({k for k, _ in movement}) == 120
    # A position or a product in the title is not a movement.
    for key in ("FUN-HIP-02216-v1", "FUN-WBD-01730-v1", "FUN-WBD-01740-v1", "FUN-PEL-02310-v1"):
        assert not [n for k, n in movement if k == key], key


# ------------------------------------------------------------------ real chain


@pytest.mark.asyncio
async def test_round_trip_keeps_everything_older(chain_db) -> None:
    url, dsn = chain_db
    ex_before, links_before, cats_before = await _snapshot(dsn)
    assert len(ex_before) > 2800

    out = _alembic(url, "upgrade", REVISION)
    assert '"exercises_added": 538' in out and f'"links_added": {len(DATA.LINKS)}' in out
    ex_after, links_after, cats_after = after = await _snapshot(dsn)

    # Every older exercise and link is there, unchanged; 538 and the file's links are new.
    assert ex_before < ex_after and len(ex_after) - len(ex_before) == 538
    assert links_before < links_after
    assert links_after - links_before == {(ID_OF[k], str(_value_id(g, n))) for k, g, n in DATA.LINKS}
    rows = await _fetch(
        dsn,
        "SELECT id::text, bank_key, title, description, body_part, rx_mode FROM exercises WHERE id = ANY($1::uuid[]) "
        "AND clinic_id IS NULL AND is_free AND video_url IS NULL AND NOT requires_side",
        IDS,
    )
    assert rows == set(DATA.EXERCISES)

    # Values: ids, names and on / off stay, except Toys; the order is the code's order.
    old = {r[0]: r for r in cats_before}
    new = {r[0]: r for r in cats_after}
    assert len(new) - len(old) == 13
    assert {i for i in old if old[i][:3] != new[i][:3]} == set()
    assert [new[i][1:3] for i in old if old[i][4] != new[i][4]] == [("equipment", "Toys")]
    code = {str(r.id): (r.sort_order, True) for r in cats.seed_rows()}
    code |= {str(i): (s, True) for i, _g, _n, s in st.seed_rows()}
    assert {i: (r[3], r[4]) for i, r in new.items() if r[4]} == code

    # A second run changes nothing.
    again = await _run(url, rev.apply)
    assert again == {"exercises_added": 0, "exercises_restored": 0, "links_added": 0}
    assert await _snapshot(dsn) == after

    _alembic(url, "downgrade", PARENT)
    assert await _snapshot(dsn) == [ex_before, links_before, cats_before]

    _alembic(url, "upgrade", REVISION)
    assert (await _snapshot(dsn))[1:] == after[1:]


def _value_id(group: str, name: str) -> uuid.UUID:
    return category_id(group, name)


@pytest.mark.asyncio
async def test_downgrade_keeps_used_exercises_hidden(chain_db) -> None:
    url, dsn = chain_db
    links_before = await _fetch(dsn, LINKS)
    _alembic(url, "upgrade", REVISION)
    in_rx, in_template, in_photo, by_hand = IDS[0], IDS[100], IDS[200], IDS[300]
    rebounder = str(_value_id("equipment", "Rebounder"))
    conn = await asyncpg.connect(dsn)
    try:
        org = uuid.uuid4()
        await _insert(conn, "organizations", {"id": org, "type": "clinic"})
        clinic = await _clinic(conn, org, "NEW")
        user, patient, rx, template, own = (uuid.uuid4() for _ in range(5))
        await _insert(conn, "users", {"id": user, "clinic_id": clinic, "email": "el-new@avtest.com"})
        await _insert(conn, "patients", {"id": patient, "clinic_id": clinic})
        await _insert(
            conn, "prescriptions", {"id": rx, "clinic_id": clinic, "patient_id": patient, "physio_id": user}
        )
        await _insert(conn, "prescription_items", {"prescription_id": rx, "exercise_id": uuid.UUID(in_rx)})
        await _insert(conn, "exercise_templates", {"id": template, "name": "Set"})
        await _insert(conn, "exercise_template_items", {"template_id": template, "exercise_id": uuid.UUID(in_template)})
        await _insert(conn, "exercise_photos", {"clinic_id": clinic, "exercise_id": uuid.UUID(in_photo), "angle": "front"})
        # A clinic's own exercise with a new value.
        await conn.execute(
            "INSERT INTO exercises (id, clinic_id, title, is_free) VALUES ($1, $2, 'Own bounce', false)", own, clinic
        )
        await conn.execute("INSERT INTO exercise_category_links VALUES ($1, $2::uuid)", own, rebounder)
        # Hidden by hand after the upgrade: a second run leaves it.
        await conn.execute("UPDATE exercises SET rx_mode = 'HIDDEN' WHERE id = $1::uuid", by_hand)
    finally:
        await conn.close()
    assert (await _run(url, rev.apply))["exercises_restored"] == 0

    _alembic(url, "downgrade", PARENT)
    kept = {in_rx, in_template, in_photo}
    left = "SELECT id::text, rx_mode FROM exercises WHERE id = ANY($1::uuid[])"
    assert await _fetch(dsn, left, IDS) == {(i, "HIDDEN") for i in kept}
    assert await _fetch(dsn, "SELECT exercise_id::text FROM prescription_items") == {(in_rx,)}
    assert await _fetch(dsn, LINKS) == links_before | {(str(own), rebounder)}
    new_values = [str(_value_id(g, n)) for g, n, _ in DATA.NEW_VALUES]
    assert await _fetch(
        dsn, "SELECT id::text, is_active FROM exercise_categories WHERE id = ANY($1::uuid[])", new_values
    ) == {(rebounder, False)}

    out = _alembic(url, "upgrade", REVISION)
    assert '"exercises_added": 535' in out and '"exercises_restored": 3' in out
    assert await _fetch(dsn, left, IDS) == {(r[0], r[5]) for r in DATA.EXERCISES}
    assert len(await _fetch(dsn, LINKS)) == len(links_before) + len(DATA.LINKS) + 1


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["bank_key", "title", "id"])
async def test_conflict_stops_and_leaves_nothing(chain_db, kind) -> None:
    url, dsn = chain_db
    ex_id, key, title = DATA.EXERCISES[250][:3]
    row = {
        "bank_key": (uuid.uuid4(), "Something else", key),
        "title": (uuid.uuid4(), f"  {title.upper().replace(' ', '  ', 1)} ", None),
        "id": (uuid.UUID(ex_id), "Something else", "OTHER-KEY"),
    }[kind]
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            "INSERT INTO exercises (id, clinic_id, title, bank_key, is_free) VALUES ($1, NULL, $2, $3, true)", *row
        )
    finally:
        await conn.close()
    before = await _snapshot(dsn)
    with pytest.raises(subprocess.CalledProcessError) as err:
        _alembic(url, "upgrade", REVISION)
    assert "Nothing was changed" in err.value.stderr
    assert key in err.value.stderr and str(row[0]) in err.value.stderr
    assert await _snapshot(dsn) == before
    assert await _fetch(dsn, "SELECT version_num FROM alembic_version") == {(PARENT,)}


@pytest.mark.asyncio
async def test_same_title_on_a_clinic_exercise_is_no_conflict(chain_db) -> None:
    url, dsn = chain_db
    conn = await asyncpg.connect(dsn)
    try:
        org = uuid.uuid4()
        await _insert(conn, "organizations", {"id": org, "type": "clinic"})
        clinic = await _clinic(conn, org, "OWN")
        await conn.execute(
            "INSERT INTO exercises (id, clinic_id, title, is_free) VALUES ($1, $2, $3, false)",
            uuid.uuid4(), clinic, DATA.EXERCISES[5][2],
        )
    finally:
        await conn.close()
    assert '"exercises_added": 538' in _alembic(url, "upgrade", REVISION)


# ------------------------------------------------------------------ API


@pytest.mark.asyncio
async def test_api_on_the_migrated_library(chain_db) -> None:
    from tests.test_exercise_categories import _clinic as api_clinic

    url, _dsn = chain_db
    _alembic(url, "upgrade", REVISION)
    engine = create_async_engine(url, poolclass=NullPool)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _db():
        async with maker() as session:
            yield session

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _db
    try:
        async with maker() as session:
            _id, headers = await api_clinic(session)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            res = await client.get(f"{API}/exercises/categories", headers=headers)
            assert res.status_code == 200, res.text
            groups = {g["key"]: g["values"] for g in res.json()["data"]}
            assert [v["name"] for v in groups["category"]] == list(st.CATEGORY_NAMES)
            for group, names in cats.VALUES.items():
                assert [v["name"] for v in groups.get(group, [])] == list(names), group

            by_name = {v["name"]: v for v in groups["category"]}
            wanted = [(by_name[n], count) for n, (_d, count) in NEW_CATEGORY_ROWS.items()]
            for name, (domain, _count) in NEW_CATEGORY_ROWS.items():
                assert by_name[name]["parent_id"] == str(st.structure_id("domain", domain))
            for (group, name), count in NEW_VALUE_ROWS.items():
                wanted.append((next(v for v in groups[group] if v["name"] == name), count))
            for value, count in wanted:
                res = await client.get(
                    f"{API}/exercises", headers=headers, params={"category": value["id"], "page_size": 100}
                )
                assert res.status_code == 200, res.text
                assert value["count"] == res.json()["meta"]["total"] == count, value["name"]
                assert {e["id"] for e in res.json()["data"]} <= set(IDS)

            res = await client.get(f"{API}/exercises", headers=headers, params={"search": "Spiderman lunge"})
            assert [e["id"] for e in res.json()["data"]] == [ID_OF["MOB-HIP-02236-v1"]]
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        await engine.dispose()
