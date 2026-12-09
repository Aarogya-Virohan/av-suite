"""L-PHONE: phone numbers through the API. Stored as E.164, found in any typed
format, matched between lead and patient, and linked to WhatsApp with digits only."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.lead import Lead
from app.models.patient import Patient
from app.repositories.patient import PatientRepository
from app.core.security import decode_token
from tests.test_l2_security import register

API = settings.API_V1_PREFIX
E164 = "+919876543210"
FORMATS = ["9876543210", "98765 43210", "09876543210", "919876543210", "+91 98765 43210", "+91-98765-43210"]
MESSAGE = "Please enter a valid phone number."


def _items(res):
    body = res.json()
    data = body.get("data", body)
    return data.get("items") if isinstance(data, dict) else data


async def _patient(client, headers, phone, first="Anita"):
    res = await client.post(
        f"{API}/patients",
        json={"first_name": first, "last_name": "Sharma", "phone": phone, "age": 40},
        headers=headers,
    )
    assert res.status_code in (200, 201), res.text
    return res.json()["data"]


async def _lead(client, headers, phone, name="Lead Person"):
    res = await client.post(f"{API}/leads", json={"name": name, "phone": phone, "stage": "new"}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


# --- stored as E.164 ----------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("typed", FORMATS)
async def test_every_form_stores_e164(client: AsyncClient, typed):
    _, headers, _ = await register(client)
    assert (await _patient(client, headers, typed))["phone"] == E164
    assert (await _lead(client, headers, typed))["phone"] == E164


@pytest.mark.asyncio
async def test_international_number_keeps_its_country_code(client: AsyncClient):
    _, headers, _ = await register(client)
    assert (await _patient(client, headers, "+44 20 7183 8750"))["phone"] == "+442071838750"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["12345", "abcdefghij", "98765 4321O", "1" * 50, "+91 12345"])
async def test_invalid_number_is_422_with_the_calm_message_on_every_form(client: AsyncClient, bad):
    clinic_id, headers, _ = await register(client)
    for path, body in (
        ("patients", {"first_name": "Anita", "last_name": "S", "phone": bad, "age": 30}),
        ("leads", {"name": "Lead Person", "phone": bad}),
    ):
        res = await client.post(f"{API}/{path}", json=body, headers=headers)
        assert res.status_code == 422, (path, res.text)
        assert res.json()["detail"][0]["msg"] == MESSAGE
    booking = await client.post(
        f"{API}/booking/request", params={"clinic_id": str(clinic_id)},
        json={"first_name": "Visitor", "last_name": "One", "age": 30, "consent": True,
              "phone": bad, "chief_complaint": "neck"},
    )
    assert booking.status_code == 422 and booking.json()["detail"][0]["msg"] == MESSAGE
    clinic = await client.patch(f"{API}/settings/clinic", json={"phone": bad}, headers=headers)
    assert clinic.status_code == 422 and clinic.json()["detail"][0]["msg"] == MESSAGE
    user = await client.post(
        f"{API}/users",
        json={"email": f"s-{uuid.uuid4()}@avtest.com", "password": "Password123!", "first_name": "S",
              "last_name": "M", "role": "therapist", "phone": bad},
        headers=headers,
    )
    assert user.status_code == 422 and user.json()["detail"][0]["msg"] == MESSAGE


@pytest.mark.asyncio
async def test_clinic_staff_and_blank_phones(client: AsyncClient):
    _, headers, _ = await register(client)
    clinic = await client.patch(f"{API}/settings/clinic", json={"phone": "098765 43210"}, headers=headers)
    assert clinic.status_code == 200 and clinic.json()["phone"] == E164
    cleared = await client.patch(f"{API}/settings/clinic", json={"phone": ""}, headers=headers)
    assert cleared.status_code == 200 and cleared.json()["phone"] is None
    user = await client.post(
        f"{API}/users",
        json={"email": f"s-{uuid.uuid4()}@avtest.com", "password": "Password123!", "first_name": "S",
              "last_name": "M", "role": "therapist", "phone": "+91 98765 43210"},
        headers=headers,
    )
    assert user.status_code == 201, user.text
    assert user.json()["data"]["phone"] == E164
    # A patient may have no phone at all.
    res = await client.post(
        f"{API}/patients", json={"first_name": "No", "last_name": "Phone", "age": 30, "phone": ""}, headers=headers
    )
    assert res.status_code in (200, 201) and res.json()["data"]["phone"] is None


# --- search in any format -----------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("query", [*FORMATS, "9876543", "09876543", "+91 98765", "91 98765 43"])
async def test_patient_search_finds_the_number_in_any_format(client: AsyncClient, query):
    _, headers, _ = await register(client)
    mine = await _patient(client, headers, "9876543210", first="Anita")
    await _patient(client, headers, "9123456780", first="Other")
    res = await client.get(f"{API}/patients", params={"search": query}, headers=headers)
    assert res.status_code == 200, res.text
    ids = [p["id"] for p in res.json()["data"]]
    assert mine["id"] in ids
    assert len(ids) == 1


@pytest.mark.asyncio
async def test_patient_search_by_name_and_patient_number_still_works(client: AsyncClient):
    _, headers, _ = await register(client)
    mine = await _patient(client, headers, "9876543210", first="Anita")
    by_name = await client.get(f"{API}/patients", params={"search": "Anit"}, headers=headers)
    assert [p["id"] for p in by_name.json()["data"]] == [mine["id"]]
    by_number = await client.get(f"{API}/patients", params={"search": str(mine["display_number"])}, headers=headers)
    assert mine["id"] in [p["id"] for p in by_number.json()["data"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("query", [*FORMATS, "98765", "+91 98765 4"])
async def test_lead_search_finds_the_number_in_any_format(client: AsyncClient, query):
    _, headers, _ = await register(client)
    mine = await _lead(client, headers, "09876543210", name="Mine")
    await _lead(client, headers, "9123456780", name="Other")
    res = await client.get(f"{API}/leads", params={"search": query}, headers=headers)
    assert res.status_code == 200, res.text
    assert [lead["id"] for lead in _items(res)] == [mine["id"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("query", FORMATS)
async def test_booking_request_search_finds_the_number_in_any_format(client: AsyncClient, query):
    clinic_id, headers, _ = await register(client)
    for phone, name in (("9876543210", "Mine"), ("9123456780", "Other")):
        res = await client.post(
            f"{API}/booking/request", params={"clinic_id": str(clinic_id)},
            json={"first_name": name, "last_name": "Visitor", "age": 30, "consent": True,
                  "phone": phone, "chief_complaint": "neck"},
        )
        assert res.status_code == 201, res.text
    res = await client.get(f"{API}/appointment-requests", params={"search": query}, headers=headers)
    assert res.status_code == 200, res.text
    assert [r["name"] for r in _items(res)] == ["Mine Visitor"]


# --- lead and patient match on the normalized number ---------------------------------------------

@pytest.mark.asyncio
async def test_lead_and_patient_match_whatever_the_typing(client: AsyncClient, db_session: AsyncSession):
    clinic_id, headers, _ = await register(client)
    lead = await _lead(client, headers, "098765 43210")
    patient = await _patient(client, headers, "+91 98765 43210")
    other = await _patient(client, headers, "9123456780", first="Other")
    assert lead["phone"] == patient["phone"] == E164

    repo = PatientRepository(db_session)
    found = await repo.find_by_phone(lead["phone"], clinic_id=clinic_id)
    assert [str(p.id) for p in found] == [patient["id"]]
    # The number typed any way round finds the same patient; a number that is not valid finds nobody.
    for typed in FORMATS:
        assert [str(p.id) for p in await repo.find_by_phone(typed, clinic_id=clinic_id)] == [patient["id"]]
    assert await repo.find_by_phone("12345", clinic_id=clinic_id) == []
    assert str(other["id"]) not in [str(p.id) for p in found]


@pytest.mark.asyncio
async def test_match_does_not_cross_clinics(client: AsyncClient, db_session: AsyncSession):
    clinic_a, headers_a, _ = await register(client, "Clinic A")
    clinic_b, _, _ = await register(client, "Clinic B")
    await _patient(client, headers_a, "9876543210")
    repo = PatientRepository(db_session)
    assert await repo.find_by_phone(E164, clinic_id=clinic_b) == []
    assert len(await repo.find_by_phone(E164, clinic_id=clinic_a)) == 1


@pytest.mark.asyncio
async def test_convert_lead_keeps_the_normalized_number(client: AsyncClient):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers, "09876543210")
    res = await client.post(f"{API}/leads/{lead['id']}/convert", json={"age": 33}, headers=headers)
    assert res.status_code == 200, res.text
    patients = await client.get(f"{API}/patients", params={"search": "+91 98765 43210"}, headers=headers)
    assert [p["phone"] for p in patients.json()["data"]] == [E164]


@pytest.mark.asyncio
async def test_booking_approval_links_to_the_existing_patient_and_builds_the_wa_me_link(client: AsyncClient):
    clinic_id, headers, _ = await register(client)
    therapist = decode_token(headers["Authorization"].split()[1])["sub"]
    patient = await _patient(client, headers, "+91 98765 43210")
    res = await client.post(
        f"{API}/booking/request", params={"clinic_id": str(clinic_id)},
        json={"first_name": "Anita", "last_name": "Sharma", "age": 30, "consent": True,
              "phone": "098765 43210", "chief_complaint": "neck"},
    )
    assert res.status_code == 201, res.text
    req_id = res.json().get("data", res.json())["id"]
    approved = await client.post(
        f"{API}/appointment-requests/{req_id}/approve", json={"therapist_id": therapist, "patient_id": patient["id"]}, headers=headers
    )
    assert approved.status_code == 200, approved.text
    body = approved.json().get("data", approved.json())
    # No second patient: the same number, typed another way, is the same patient.
    listing = await client.get(f"{API}/patients", params={"search": "9876543210"}, headers=headers)
    assert [p["id"] for p in listing.json()["data"]] == [patient["id"]]
    link = body["whatsapp_link"]
    assert link.startswith("https://wa.me/919876543210?text=")
    assert "+" not in link.split("?")[0] and " " not in link.split("?")[0]


# --- old rows the migration could not read keep working -----------------------------------------

@pytest.mark.asyncio
async def test_old_unreadable_numbers_are_still_listed_and_other_edits_still_save(
    client: AsyncClient, db_session: AsyncSession
):
    clinic_id, headers, _ = await register(client)
    patient = await _patient(client, headers, "9876543210")
    lead = await _lead(client, headers, "9876543210")
    await db_session.execute(update(Patient).where(Patient.id == uuid.UUID(patient["id"])).values(phone="call after 5pm"))
    await db_session.execute(update(Lead).where(Lead.id == uuid.UUID(lead["id"])).values(phone="14416"))
    await db_session.commit()

    got = await client.get(f"{API}/patients/{patient['id']}", headers=headers)
    assert got.status_code == 200 and got.json()["data"]["phone"] == "call after 5pm"
    listed = await client.get(f"{API}/patients", headers=headers)
    assert listed.status_code == 200
    leads = await client.get(f"{API}/leads", headers=headers)
    assert leads.status_code == 200 and "14416" in [lead_["phone"] for lead_ in _items(leads)]

    # An edit that does not send the phone does not touch it, and does not fail.
    edited = await client.patch(f"{API}/patients/{patient['id']}", json={"first_name": "Anita2"}, headers=headers)
    assert edited.status_code == 200, edited.text
    row = (await db_session.execute(select(Patient.phone).where(Patient.id == uuid.UUID(patient["id"])))).scalar_one()
    assert row == "call after 5pm"
    # Sending a real number fixes it.
    fixed = await client.patch(f"{API}/patients/{patient['id']}", json={"phone": "9876543210"}, headers=headers)
    assert fixed.status_code == 200 and fixed.json()["data"]["phone"] == E164
