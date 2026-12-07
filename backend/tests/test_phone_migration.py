"""Migration phone20261207: stored phone numbers become E.164.
Runs on a throw-away database: upgrade, downgrade, upgrade."""

from __future__ import annotations

import importlib.util
import uuid

import asyncpg
import pytest

from app.core.config import settings
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import BACKEND_DIR, _alembic

REVISION = "phone20261207"
PARENT = "opw20261207"

_spec = importlib.util.spec_from_file_location("phone_rev", BACKEND_DIR / "alembic/versions/20261207_phone_e164.py")
rev = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rev)

# (typed, expected after the migration). None = cannot be read, stays as typed.
CASES: list[tuple[str, str | None]] = [
    ("9876543210", "+919876543210"),
    ("98765 43210", "+919876543210"),
    ("09876543210", "+919876543210"),
    ("919876543210", "+919876543210"),
    ("+91 98765-43210", "+919876543210"),
    ("+919876543210", "+919876543210"),  # already E.164
    ("+14155552671", "+14155552671"),
    ("+44 20 7183 8750", "+442071838750"),
    ("12345", None),
    ("14416", None),
    ("call after 5pm", None),
    ("98765 4321O", None),
    ("1111111111", None),
]


def test_revision_chain_and_reading_rules_match_the_app():
    assert rev.revision == REVISION and rev.down_revision == PARENT
    from app.utils.phone import normalize_phone

    for typed, expected in CASES:
        assert rev.to_e164(typed) == expected
        assert normalize_phone(typed) == expected


async def _seed(conn):
    org = uuid.uuid4()
    await _insert(conn, "organizations", {"id": org, "type": "clinic", "contact_phone": "09811122233"})
    clinic = uuid.uuid4()
    await _insert(conn, "clinics", {"id": clinic, "name": "Phone Clinic", "code": "PHC", "slug": "phone-clinic",
                                    "organization_id": org, "client_type": "clinic", "type": "clinic",
                                    "phone": "0124 4567890"})
    ids: dict[str, list[tuple[uuid.UUID, str, str | None]]] = {}
    number = 0
    for table in ("patients", "leads", "appointment_requests", "users", "psychosocial_referral_contacts"):
        ids[table] = []
        for typed, expected in CASES:
            rid = uuid.uuid4()
            values = {"id": rid, "clinic_id": clinic, "phone": typed}
            if table == "patients":
                number += 1
                values["display_number"] = number
            if table == "users":
                values["email"] = f"{rid.hex[:10]}@x.in"
            if table == "psychosocial_referral_contacts":
                values.update(name="Ward", role="Doctor")
            await _insert(conn, table, values)
            ids[table].append((rid, typed, expected))
    # No number at all must stay exactly as it is: null on every nullable column, blank text where allowed.
    blank = uuid.uuid4()
    await _insert(conn, "patients", {"id": blank, "clinic_id": clinic, "phone": None, "display_number": 999})
    return org, clinic, ids, blank


@pytest.mark.asyncio
async def test_round_trip_normalizes_valid_numbers_and_keeps_the_rest(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        try:
            org, clinic, ids, blank = await _seed(conn)
            stamp_before = {
                t: await conn.fetch(f"SELECT id, updated_at FROM {t} ORDER BY id")
                for t in ("patients", "leads", "users", "clinics")
            }
            count_before = {t: await conn.fetchval(f"SELECT count(*) FROM {t}") for t in ids}
        finally:
            await conn.close()

        out = _alembic(url, "upgrade", REVISION)
        # The counts reach the log: 5 values per table cannot be read (12345, 14416, text, letter O, 1111111111).
        assert "phone E.164 patients.phone: 13 read, 6 rewritten, 2 already E.164, 5 left as typed" in out

        conn = await asyncpg.connect(dsn)
        try:
            for table, rows in ids.items():
                assert await conn.fetchval(f"SELECT count(*) FROM {table}") == count_before[table]  # nothing deleted
                for rid, typed, expected in rows:
                    got = await conn.fetchval(f"SELECT phone FROM {table} WHERE id = $1", rid)
                    assert got == (expected if expected is not None else typed), (table, typed)
            assert await conn.fetchval("SELECT phone FROM patients WHERE id = $1", blank) is None
            assert await conn.fetchval("SELECT phone FROM clinics WHERE id = $1", clinic) == "+911244567890"
            assert await conn.fetchval("SELECT contact_phone FROM organizations WHERE id = $1", org) == "+919811122233"
            # No row looks edited: updated_at is untouched.
            for t, before in stamp_before.items():
                assert await conn.fetch(f"SELECT id, updated_at FROM {t} ORDER BY id") == before
            snapshot = {t: await conn.fetch(f"SELECT id, phone FROM {t} ORDER BY id") for t in ids}
        finally:
            await conn.close()

        # Downgrade cannot restore the old text: numbers stay, nothing is lost, the log says so.
        down = _alembic(url, "downgrade", PARENT)
        assert "cannot be restored" in down
        conn = await asyncpg.connect(dsn)
        try:
            assert {t: await conn.fetch(f"SELECT id, phone FROM {t} ORDER BY id") for t in ids} == snapshot
        finally:
            await conn.close()

        # Up again: already E.164, so nothing is rewritten a second time.
        again = _alembic(url, "upgrade", "head")
        assert "phone E.164 patients.phone: 13 read, 0 rewritten, 8 already E.164, 5 left as typed" in again
        conn = await asyncpg.connect(dsn)
        try:
            assert {t: await conn.fetch(f"SELECT id, phone FROM {t} ORDER BY id") for t in ids} == snapshot
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)
