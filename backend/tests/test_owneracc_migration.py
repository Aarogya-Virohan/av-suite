"""Revision owneracc20261220 (lane OWNER-ACCESS, S-D-044): admins who are not the
clinic owner lose their stored screening.view / screening.refer rows.

The SQL owner rule of the migration must pick the same person as
app/services/clinic_owner.clinic_owner_id in every case."""

from __future__ import annotations

import importlib.util
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import asyncpg
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.services.clinic_owner import clinic_owner_id
from tests.test_auth_a_migration import _clinic, _source, _user
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "owneracc20261220"
PARENT = "mfaprep20261216"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _owner_sql() -> str:
    path = BACKEND_DIR / "alembic" / "versions" / "20261220_owner_screening_access.py"
    spec = importlib.util.spec_from_file_location("owneracc", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module.OWNER_SQL


async def _member(conn, clinic, user, role="admin", at=T0):
    await _insert(conn, "memberships", {"id": uuid.uuid4(), "user_id": user, "clinic_id": clinic,
                                        "role": role, "created_at": at})


async def _org_owner(conn, clinic, user):
    org = await conn.fetchval("SELECT organization_id FROM clinics WHERE id = $1", clinic)
    await _insert(conn, "organization_memberships", {"id": uuid.uuid4(), "organization_id": org,
                                                      "user_id": user, "role": "org_owner"})


async def _perm(conn, clinic, user, key, scope) -> uuid.UUID:
    rid = uuid.uuid4()
    await _insert(conn, "user_permissions", {"id": rid, "clinic_id": clinic, "user_id": user,
                                             "capability_key": key, "scope": scope})
    return rid


async def _seed(conn) -> dict:
    s: dict = {"clinics": [], "keep": [], "gone": []}

    async def answers(clinic, user, scope, outcome):
        for key in ("screening.view", "screening.refer"):
            s[outcome].append(await _perm(conn, clinic, user, key, scope))

    # 1. org_owner present, joined later than another admin
    c1 = await _clinic(conn)
    old, boss = await _user(conn, c1), await _user(conn, c1)
    await _member(conn, c1, old, at=T0)
    await _member(conn, c1, boss, at=T0 + timedelta(days=5))
    await _org_owner(conn, c1, boss)
    await answers(c1, boss, "all", "keep")
    await answers(c1, old, "all", "gone")
    # 2. no org_owner (clinic added to an existing organisation): oldest admin
    c2 = await _clinic(conn)
    first, second, third = [await _user(conn, c2) for _ in range(3)]
    await _member(conn, c2, first, at=T0)
    await _member(conn, c2, second, at=T0 + timedelta(hours=1))
    await _member(conn, c2, third, at=T0 + timedelta(hours=2))
    await answers(c2, first, "all", "keep")
    await answers(c2, second, "own", "gone")
    await answers(c2, third, "none", "keep")  # "none" stays
    s["keep"].append(await _perm(conn, c2, second, "screening.configure", "all"))  # other key
    therapist = await _user(conn, c2, role="therapist")
    await _member(conn, c2, therapist, role="therapist")
    await answers(c2, therapist, "all", "keep")
    # 3. two admins, same created_at: lowest user id
    c3 = await _clinic(conn)
    ids = sorted([uuid.uuid4(), uuid.uuid4()])
    for uid in ids:
        await _user(conn, c3, id=uid)
        await _member(conn, c3, uid, at=T0)
    await answers(c3, ids[0], "all", "keep")
    await answers(c3, ids[1], "all", "gone")
    # 4. one person in two clinics: owner in c4, not in c5
    c4, c5 = await _clinic(conn), await _clinic(conn)
    person = await _user(conn, c4)
    other = await _user(conn, c5)
    await _member(conn, c4, person, at=T0)
    await _member(conn, c5, other, at=T0)
    await _member(conn, c5, person, at=T0 + timedelta(days=1))
    await answers(c4, person, "all", "keep")
    await answers(c5, person, "all", "gone")
    await answers(c5, other, "all", "keep")
    s["clinics"] = [c1, c2, c3, c4, c5]
    s["owners"] = {c1: boss, c2: first, c3: ids[0], c4: person, c5: other}
    return s


async def _present(conn, ids) -> set:
    rows = await conn.fetch("SELECT id FROM user_permissions WHERE id = ANY($1::uuid[])", list(ids))
    return {r[0] for r in rows}


@pytest.mark.asyncio
async def test_sql_rule_matches_clinic_owner_id_and_up_down_up():
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            s = await _seed(conn)
            sql_owners = {r[0]: r[1] for r in await conn.fetch(_owner_sql())}
            orgs = {c: await conn.fetchval("SELECT organization_id FROM clinics WHERE id = $1", c) for c in s["clinics"]}
        finally:
            await conn.close()

        engine = create_async_engine(url)
        try:
            async with AsyncSession(engine) as db:
                for clinic in s["clinics"]:
                    app_owner = await clinic_owner_id(db, SimpleNamespace(id=clinic, organization_id=orgs[clinic]))
                    assert app_owner == sql_owners[clinic] == s["owners"][clinic], clinic
        finally:
            await engine.dispose()

        out = _alembic(url, "upgrade", REVISION)
        assert "8 rows deleted for 4 admins (not the owner) in 4 clinics" in out, out
        conn = await asyncpg.connect(dsn)
        try:
            assert await _present(conn, s["gone"]) == set()
            assert await _present(conn, s["keep"]) == set(s["keep"])
        finally:
            await conn.close()

        out = _alembic(url, "downgrade", PARENT)
        assert "nothing is changed" in out, out
        conn = await asyncpg.connect(dsn)
        try:
            assert await conn.fetchval("SELECT version_num FROM alembic_version") == PARENT
            assert await _present(conn, s["keep"]) == set(s["keep"])
        finally:
            await conn.close()

        out = _alembic(url, "upgrade", REVISION)
        assert "0 rows deleted" in out, out
        conn = await asyncpg.connect(dsn)
        try:
            assert await conn.fetchval("SELECT version_num FROM alembic_version") == REVISION
            assert await _present(conn, s["keep"]) == set(s["keep"])
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)
