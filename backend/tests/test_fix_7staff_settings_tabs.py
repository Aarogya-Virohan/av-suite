"""BT-B7: clinic settings open in two tabs no longer overwrite each other."""

from __future__ import annotations

import asyncio
import uuid

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.database import get_db
from app.main import app
from app.models.audit import AuditLog
from tests.test_l2_security import API, register

CLINIC = f"{API}/settings/clinic"


async def test_second_tab_is_told_and_saves_nothing(client: AsyncClient, db_session):
    _, admin, _ = await register(client)
    opened = (await client.get(CLINIC, headers=admin)).json()

    first = await client.patch(CLINIC, headers=admin, json={"city": "Pune", "expected_updated_at": opened["updated_at"]})
    assert first.status_code == 200 and first.json()["city"] == "Pune"
    late = await client.patch(CLINIC, headers=admin, json={"state": "Goa", "expected_updated_at": opened["updated_at"]})
    assert late.status_code == 409
    assert late.json()["detail"] == {
        "code": "CHANGED_ELSEWHERE",
        "message": "Someone else changed this in the meantime. Reload to see the new version.",
    }
    now = (await client.get(CLINIC, headers=admin)).json()
    assert (now["city"], now["state"]) == ("Pune", None)

    # The person who saved uses the new value of the answer and is not blocked.
    own = await client.patch(CLINIC, headers=admin, json={"state": "Goa", "expected_updated_at": first.json()["updated_at"]})
    assert own.status_code == 200 and own.json()["state"] == "Goa"
    # An old page sends nothing: as before.
    assert (await client.patch(CLINIC, headers=admin, json={"city": "Delhi"})).status_code == 200
    # The check value is not a setting: it is in no audit row, and alone it changes nothing.
    alone = await client.patch(CLINIC, headers=admin, json={"expected_updated_at": opened["updated_at"]})
    assert alone.status_code == 200 and alone.json()["city"] == "Delhi"
    logs = (await db_session.scalars(select(AuditLog).where(AuditLog.entity_id == uuid.UUID(opened["id"])))).all()
    assert logs and not any("expected_updated_at" in (row.details or {}) for row in logs)


async def test_two_saves_at_the_same_moment(client: AsyncClient, sessionmaker):
    _, admin, _ = await register(client)
    opened = (await client.get(CLINIC, headers=admin)).json()

    async def own_session():
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_db] = own_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        answers = await asyncio.gather(*(
            c.patch(CLINIC, headers=admin, json={"city": f"City {n}", "expected_updated_at": opened["updated_at"]})
            for n in range(5)
        ))
    assert sorted(a.status_code for a in answers) == [200, 409, 409, 409, 409]
