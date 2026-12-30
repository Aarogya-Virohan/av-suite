"""Lane 6-VISITS: visit length, cancelled visits in the count, therapist change
and moving a visit that is over."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.appointment import Appointment
from app.models.membership import Membership
from app.models.patient import Patient
from app.models.user import User

pytestmark = pytest.mark.asyncio
URL = f"{settings.API_V1_PREFIX}/appointments"
AT = "2027-06-01T10:00:00+05:30"


@pytest.fixture
async def clinic(client: AsyncClient, db_session: AsyncSession):
    res = await client.post(
        f"{settings.API_V1_PREFIX}/auth/register",
        json={
            "clinic_name": f"Visits {uuid4().hex[:8]}", "email": f"visit_{uuid4().hex[:10]}@test.com",
            "password": "Password123!", "first_name": "Visit", "last_name": "Admin",
        },
    )
    assert res.status_code in (200, 201), res.text
    token = res.json()["data"]["access_token"]
    claims = jwt.decode(token, options={"verify_signature": False})
    clinic_id = UUID(claims["clinic_id"])
    patient = Patient(id=uuid4(), clinic_id=clinic_id, display_number=1, first_name="Asha", last_name="Verma", age=30)
    second = User(id=uuid4(), clinic_id=clinic_id, email=f"t_{uuid4().hex[:10]}@test.com", password_hash="x",
                  role="therapist", first_name="Second", last_name="Therapist", is_active=True)
    db_session.add_all([patient, second])
    await db_session.commit()
    db_session.add(Membership(user_id=second.id, clinic_id=clinic_id, role="therapist"))
    await db_session.commit()

    class C:
        headers = {"Authorization": f"Bearer {token}"}
        id = clinic_id
        patient_id = str(patient.id)
        user_id = claims["sub"]
        second_id = str(second.id)

        async def book(self, **kw):
            body = {"patient_id": self.patient_id, "therapist_id": self.user_id, "scheduled_at": AT, "duration_minutes": 30, **kw}
            return await client.post(URL, json=body, headers=self.headers)

        async def patch(self, id, **kw):
            return await client.patch(f"{URL}/{id}", json=kw, headers=self.headers)

    return C()


@pytest.mark.parametrize("minutes", [481, 2_147_483_648, 10**12])
async def test_too_long_visit_is_refused_in_plain_words(clinic, minutes):
    res = await clinic.book(duration_minutes=minutes)
    assert res.status_code == 422
    assert "at most 480 minutes (8 hours)" in res.json()["detail"][0]["msg"]
    visit = (await clinic.book(duration_minutes=480)).json()
    res = await clinic.patch(visit["id"], duration_minutes=minutes)
    assert res.status_code == 422


async def test_old_longer_visit_is_still_listed_and_can_be_closed(clinic, client, db_session):
    old = Appointment(id=uuid4(), clinic_id=clinic.id, patient_id=UUID(clinic.patient_id),
                      therapist_id=UUID(clinic.user_id), scheduled_at=datetime.fromisoformat(AT), duration_minutes=600)
    db_session.add(old)
    await db_session.commit()
    rows = (await client.get(URL, headers=clinic.headers)).json()["items"]
    assert [r["duration_minutes"] for r in rows] == [600]
    assert (await clinic.patch(old.id, status="completed")).status_code == 200


async def test_list_says_how_many_are_cancelled(clinic, client):
    ids = [(await clinic.book()).json()["id"] for _ in range(3)]
    await clinic.patch(ids[0], status="cancelled")
    body = (await client.get(URL, headers=clinic.headers, params={"date": "2027-06-01"})).json()
    assert (body["total"], body["cancelled_total"]) == (3, 1)  # total stays: paging needs it
    body = (await client.get(URL, headers=clinic.headers, params={"date": "2027-06-02"})).json()
    assert (body["total"], body["cancelled_total"]) == (0, 0)
    body = (await client.get(URL, headers=clinic.headers, params={"status": "cancelled"})).json()
    assert (body["total"], body["cancelled_total"]) == (1, None)


async def test_reschedule_can_change_the_therapist(clinic):
    visit = (await clinic.book()).json()
    res = await clinic.patch(visit["id"], therapist_id=clinic.second_id)
    assert res.status_code == 200
    assert (res.json()["therapist_id"], res.json()["therapist_name"]) == (clinic.second_id, "Second Therapist")
    assert res.json()["scheduled_at"] == visit["scheduled_at"]


@pytest.mark.parametrize("status", ["cancelled", "completed"])
async def test_closed_visit_is_not_moved(clinic, status):
    visit = (await clinic.book()).json()
    await clinic.patch(visit["id"], status=status)
    for change in ({"scheduled_at": "2027-07-01T10:00:00+05:30"}, {"duration_minutes": 45}, {"therapist_id": clinic.second_id}):
        res = await clinic.patch(visit["id"], **change)
        assert res.status_code == 400
        assert res.json()["detail"] == f"This visit is {status}. Set it to Scheduled first, then reschedule it."
    # the same values are no move, and opening it again allows one, also in one call
    assert (await clinic.patch(visit["id"], scheduled_at=AT, duration_minutes=30)).status_code == 200
    res = await clinic.patch(visit["id"], status="scheduled", scheduled_at="2027-07-01T10:00:00+05:30")
    assert res.status_code == 200
    assert res.json()["status"] == "scheduled"


async def test_missed_visit_can_be_moved(clinic):
    visit = (await clinic.book()).json()
    await clinic.patch(visit["id"], status="no_show")
    assert (await clinic.patch(visit["id"], scheduled_at="2027-07-01T10:00:00+05:30")).status_code == 200


async def test_messages_carry_no_ids(clinic):
    unknown = str(uuid4())
    for body in ({"patient_id": unknown}, {"therapist_id": unknown}):
        res = await clinic.book(**body)
        assert res.status_code == 400
        assert unknown not in res.text and str(clinic.id) not in res.text
