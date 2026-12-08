"""CRM batch 2 (30 Nov 2026): age or date of birth is required when a lead is
converted to a patient and when approving a booking request creates one.
Same rule as creating a patient (#87)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.booking import AppointmentRequest
from app.models.patient import Patient
from app.utils.phone import normalize_phone
from tests.test_l2_security import register, staff

API = settings.API_V1_PREFIX


async def _lead(client, headers) -> str:
    res = await client.post(
        f"{API}/leads", json={"name": "Lead Person", "phone": "9000000011", "stage": "qualified"}, headers=headers
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


async def _booking(db: AsyncSession, clinic_id, phone=None, **extra) -> str:
    """A request as stored before the patient form asked for age or date of
    birth: the public form can no longer make one without either."""

    if isinstance(extra.get("date_of_birth"), str):
        extra["date_of_birth"] = date.fromisoformat(extra["date_of_birth"])
    request = AppointmentRequest(
        clinic_id=clinic_id,
        name="Booking Person",
        phone=normalize_phone(phone or f"98{uuid.uuid4().int % 10**8:08d}"),
        chief_complaint="neck",
        **extra,
    )
    db.add(request)
    await db.commit()
    return str(request.id)


async def _patients(db: AsyncSession, clinic_id) -> int:
    return await db.scalar(select(func.count()).select_from(Patient).where(Patient.clinic_id == clinic_id))


# --- lead convert ------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_convert_without_body_is_422_and_nothing_is_created(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers, _ = await register(client)
    lead_id = await _lead(client, headers)
    res = await client.post(f"{API}/leads/{lead_id}/convert", headers=headers)
    assert res.status_code == 422
    assert await _patients(db_session, clinic_id) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{}, {"age": None}, {"date_of_birth": ""}, {"age": 131}, {"age": -1}, {"date_of_birth": "2999-01-01"}])
async def test_convert_needs_a_valid_age_or_dob(client: AsyncClient, db_session: AsyncSession, body):
    clinic_id, headers, _ = await register(client)
    lead_id = await _lead(client, headers)
    res = await client.post(f"{API}/leads/{lead_id}/convert", json=body, headers=headers)
    assert res.status_code == 422, res.text
    assert await _patients(db_session, clinic_id) == 0
    lead = await client.get(f"{API}/leads/{lead_id}", headers=headers)
    assert lead.json().get("data", lead.json())["stage"] == "qualified"  # not converted


@pytest.mark.asyncio
@pytest.mark.parametrize("body,field", [({"age": 34}, "age"), ({"date_of_birth": "1990-05-04"}, "date_of_birth")])
async def test_convert_with_age_or_dob_makes_the_patient_with_it(client, db_session, body, field):
    clinic_id, headers, _ = await register(client)
    lead_id = await _lead(client, headers)
    res = await client.post(f"{API}/leads/{lead_id}/convert", json=body, headers=headers)
    assert res.status_code == 200, res.text
    patient = await db_session.get(Patient, uuid.UUID(res.json()["patient_id"]))
    assert getattr(patient, field) is not None
    if field == "age":
        assert patient.age == 34
    assert res.json()["lead"]["stage"] == "converted"


@pytest.mark.asyncio
async def test_convert_twice_is_still_refused(client, db_session):
    _, headers, _ = await register(client)
    lead_id = await _lead(client, headers)
    assert (await client.post(f"{API}/leads/{lead_id}/convert", json={"age": 30}, headers=headers)).status_code == 200
    again = await client.post(f"{API}/leads/{lead_id}/convert", json={"age": 30}, headers=headers)
    assert again.status_code == 400


# --- booking approve ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_approve_new_patient_without_any_age_is_400_and_leaves_nothing(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    req_id = await _booking(db_session, clinic_id)  # no age on the request
    before = await _patients(db_session, clinic_id)
    res = await client.post(
        f"{API}/appointment-requests/{req_id}/approve", json={"therapist_id": therapist, "create_new": True}, headers=headers
    )
    assert res.status_code == 400
    assert "Age or date of birth is required" in res.text
    assert await _patients(db_session, clinic_id) == before
    pending = await client.get(f"{API}/appointment-requests", headers=headers)
    items = pending.json().get("data", pending.json())
    items = items.get("items") if isinstance(items, dict) else items
    assert next(r for r in items if r["id"] == req_id)["status"] == "pending"


@pytest.mark.asyncio
@pytest.mark.parametrize("extra,field", [({"age": 41}, "age"), ({"date_of_birth": "1985-02-03"}, "date_of_birth")])
async def test_approve_with_age_or_dob_from_staff_creates_the_patient_with_it(client, db_session, extra, field):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    req_id = await _booking(db_session, clinic_id)
    res = await client.post(
        f"{API}/appointment-requests/{req_id}/approve", json={"therapist_id": therapist, "create_new": True, **extra}, headers=headers
    )
    assert res.status_code == 200, res.text
    patient = await db_session.get(Patient, uuid.UUID(res.json()["data"]["patient_id"]))
    assert getattr(patient, field) is not None


@pytest.mark.asyncio
async def test_approve_uses_the_age_the_request_already_has(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    req_id = await _booking(db_session, clinic_id, age=52)
    res = await client.post(
        f"{API}/appointment-requests/{req_id}/approve", json={"therapist_id": therapist, "create_new": True}, headers=headers
    )
    assert res.status_code == 200, res.text
    patient = await db_session.get(Patient, uuid.UUID(res.json()["data"]["patient_id"]))
    assert patient.age == 52


@pytest.mark.asyncio
async def test_staff_age_wins_over_the_request_age(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    req_id = await _booking(db_session, clinic_id, age=52)
    res = await client.post(
        f"{API}/appointment-requests/{req_id}/approve", json={"therapist_id": therapist, "create_new": True, "age": 53}, headers=headers
    )
    assert res.status_code == 200, res.text
    assert (await db_session.get(Patient, uuid.UUID(res.json()["data"]["patient_id"]))).age == 53


@pytest.mark.asyncio
async def test_approve_for_an_existing_patient_needs_no_age(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    phone = "9811122233"
    made = await client.post(
        f"{API}/patients", json={"first_name": "Old", "last_name": "Patient", "phone": phone, "age": 60}, headers=headers
    )
    assert made.status_code in (200, 201), made.text
    req_id = await _booking(db_session, clinic_id, phone=phone)
    before = await _patients(db_session, clinic_id)
    res = await client.post(
        f"{API}/appointment-requests/{req_id}/approve", json={"therapist_id": therapist, "patient_id": made.json()["data"]["id"]}, headers=headers
    )
    assert res.status_code == 200, res.text
    assert await _patients(db_session, clinic_id) == before  # matched, nothing new
