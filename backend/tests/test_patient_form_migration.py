"""Migration patientform20261208 on a throw-away database: up, down, up."""

from __future__ import annotations

import uuid

import asyncpg
import pytest

from app.core.config import settings
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_d043_migration import _insert
from tests.test_s2_migration import _alembic

REVISION = "patientform20261208"
PARENT = "phone20261207"
NEW_COLUMNS = {"first_name", "last_name", "date_of_birth", "referral_source", "preferred_language", "consent_at"}

# stored name -> (first_name, last_name)
NAMES = {
    "Asha Verma": ("Asha", "Verma"),
    "  Ravi   Kumar  Singh ": ("Ravi", "Kumar Singh"),
    "Meena": ("Meena", ""),
    "Mary\tAnn": ("Mary", "Ann"),
}


async def _columns(conn, table: str) -> set[str]:
    rows = await conn.fetch(
        "SELECT column_name FROM information_schema.columns WHERE table_name = $1", table
    )
    return {r["column_name"] for r in rows}


@pytest.mark.asyncio
async def test_up_down_up_splits_the_old_name(test_database_url_safety_check):
    source = settings.TEST_DATABASE_URL or settings.DATABASE_URL
    test_database_url_safety_check(source)
    admin_dsn, name, url, dsn = await _make_db(source)
    try:
        _alembic(url, "upgrade", PARENT)
        conn = await asyncpg.connect(dsn)
        org, clinic = uuid.uuid4(), uuid.uuid4()
        await _insert(conn, "organizations", {"id": org, "type": "clinic"})
        await _insert(conn, "clinics", {"id": clinic, "name": "Form Clinic", "code": "FRM", "slug": "form-clinic",
                                        "organization_id": org, "client_type": "clinic", "type": "clinic"})
        ids = {}
        for stored in NAMES:
            ids[stored] = uuid.uuid4()
            await _insert(conn, "appointment_requests",
                          {"id": ids[stored], "clinic_id": clinic, "name": stored, "phone": "+919876543210"})
        stamps = dict(await conn.fetch("SELECT id, updated_at FROM appointment_requests"))
        await conn.close()

        for _ in range(2):
            _alembic(url, "upgrade", REVISION)
            conn = await asyncpg.connect(dsn)
            assert NEW_COLUMNS <= await _columns(conn, "appointment_requests")
            assert "preferred_language" in await _columns(conn, "patients")
            assert await _columns(conn, "request_documents")
            for stored, expected in NAMES.items():
                row = await conn.fetchrow(
                    "SELECT name, first_name, last_name, updated_at FROM appointment_requests WHERE id = $1",
                    ids[stored],
                )
                assert (row["first_name"], row["last_name"]) == expected
                assert row["name"] == stored and row["updated_at"] == stamps[ids[stored]]
            await conn.close()

            _alembic(url, "downgrade", PARENT)
            conn = await asyncpg.connect(dsn)
            assert not (NEW_COLUMNS & await _columns(conn, "appointment_requests"))
            assert "preferred_language" not in await _columns(conn, "patients")
            assert not await _columns(conn, "request_documents")
            assert await conn.fetchval("SELECT count(*) FROM appointment_requests") == len(NAMES)
            await conn.close()

        _alembic(url, "upgrade", "head")
    finally:
        await _drop_db(admin_dsn, name)
