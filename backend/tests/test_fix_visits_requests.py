"""Lane 6-VISITS: booking requests beyond the first 100 and their search."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.enums.booking import AppointmentRequestStatus
from app.models.booking import AppointmentRequest

pytestmark = pytest.mark.asyncio
URL = f"{settings.API_V1_PREFIX}/appointment-requests"


async def _clinic(client: AsyncClient) -> tuple[UUID, dict[str, str]]:
    res = await client.post(
        f"{settings.API_V1_PREFIX}/auth/register",
        json={
            "clinic_name": f"Requests {uuid4().hex[:8]}",
            "email": f"req_{uuid4().hex[:10]}@test.com",
            "password": "Password123!",
            "first_name": "Req",
            "last_name": "Admin",
        },
    )
    assert res.status_code in (200, 201), res.text
    token = res.json()["data"]["access_token"]
    clinic_id = UUID(jwt.decode(token, options={"verify_signature": False})["clinic_id"])
    return clinic_id, {"Authorization": f"Bearer {token}"}


def _request(clinic_id: UUID, name: str, minutes: int = 0, **kw) -> AppointmentRequest:
    return AppointmentRequest(
        id=uuid4(), clinic_id=clinic_id, name=name, phone=kw.pop("phone", "+919500000000"),
        status=kw.pop("status", AppointmentRequestStatus.PENDING),
        created_at=datetime.now(timezone.utc) - timedelta(minutes=minutes), **kw,
    )


async def test_total_counts_every_request_and_pages_reach_the_oldest(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers = await _clinic(client)
    other_id, _ = await _clinic(client)
    db_session.add_all([_request(clinic_id, f"Person {i:03d}", minutes=i) for i in range(120)])
    db_session.add_all([_request(clinic_id, f"Done {i}", status=AppointmentRequestStatus.APPROVED) for i in range(3)])
    db_session.add_all([_request(other_id, f"Elsewhere {i}") for i in range(5)])
    await db_session.commit()

    default = (await client.get(URL, headers=headers)).json()
    assert len(default["data"]) == 100
    assert default["meta"] == {"total": 123, "offset": 0, "limit": 100}

    names: list[str] = []
    for offset in (0, 50, 100):
        page = (await client.get(URL, headers=headers, params={"status": "pending", "limit": 50, "offset": offset})).json()
        assert page["meta"]["total"] == 120
        names += [r["name"] for r in page["data"]]
    assert names == [f"Person {i:03d}" for i in range(120)]


async def test_percent_and_underscore_are_plain_text(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers = await _clinic(client)
    db_session.add_all([
        _request(clinic_id, "Asha Verma"),
        _request(clinic_id, "Ravi_K 100%", phone="+919812345678"),
    ])
    await db_session.commit()

    async def found(term: str) -> list[str]:
        body = (await client.get(URL, headers=headers, params={"search": term})).json()
        assert body["meta"]["total"] == len(body["data"])
        return sorted(r["name"] for r in body["data"])

    assert await found("%") == ["Ravi_K 100%"]
    assert await found("_") == ["Ravi_K 100%"]
    assert await found("\\") == []
    assert await found("a%a") == []
    assert await found(" asha ") == ["Asha Verma"]
    assert await found("98123 45678") == ["Ravi_K 100%"]
    assert await found("   ") == ["Asha Verma", "Ravi_K 100%"]
