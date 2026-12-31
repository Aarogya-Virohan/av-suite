"""Leads: converting a lead to a patient (bug fixing lane 5-LEADS)."""

from __future__ import annotations

import asyncio
import re
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.config import settings
from app.models.patient import Patient
from app.repositories.lead import LeadRepository
from app.repositories.patient import PatientRepository
from app.repositories.user import UserRepository
from app.services.lead import LeadAlreadyConvertedError, LeadService
from tests.test_l2_security import register

API = settings.API_V1_PREFIX
UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-")

async def _lead(client, headers, name="Lead Person", **extra) -> dict:
    res = await client.post(f"{API}/leads", json={"name": name, "phone": "9811111111", **extra}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


async def _convert(client, headers, lead_id, **body):
    return await client.post(f"{API}/leads/{lead_id}/convert", json={"age": 30, **body}, headers=headers)


async def _patient_count(db, clinic_id) -> int:
    return await db.scalar(select(func.count()).select_from(Patient).where(Patient.clinic_id == clinic_id))


def _message(res) -> str:
    detail = res.json()["detail"]
    if isinstance(detail, list):
        return " ".join(d["msg"] for d in detail)
    return detail["message"] if isinstance(detail, dict) else detail


# --- LIVE-B3: the source goes with the patient, the rest stays on the lead -------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source,saved",
    [("referral", "Referral"), ("walk_in", "Walk-in"), ("social_media", "Social media"), ("other", "Other"), (None, None)],
)
async def test_convert_carries_the_source(client: AsyncClient, source, saved):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers, source=source, email="a@b.in", notes="Wants evening visits")
    res = await _convert(client, headers, lead["id"])
    assert res.status_code == 200, res.text
    patient = (await client.get(f"{API}/patients/{res.json()['patient_id']}", headers=headers)).json()["data"]
    assert patient["referral_source"] == saved
    assert patient["chief_complaint"] is None
    kept = (await client.get(f"{API}/leads/{lead['id']}", headers=headers)).json()
    assert (kept["email"], kept["notes"]) == ("a@b.in", "Wants evening visits")
    assert kept["converted_patient_id"] == res.json()["patient_id"]


# --- BT-C2, BT-D7: a name the patient list cannot read never becomes a patient ----------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["Amit (knee pain)", "आशा शर्मा", "Asha/Ravi", "a" * 255, "Asha " + "b" * 101, "Amit\nRao"])
async def test_a_name_patients_cannot_have_is_refused(client: AsyncClient, db_session, name):
    clinic_id, headers, _ = await register(client)
    lead = await _lead(client, headers, name=name)  # the lead itself may keep it
    res = await _convert(client, headers, lead["id"])
    assert res.status_code == 400, res.text
    assert "name" in _message(res).lower() and "Error" not in _message(res)
    assert await _patient_count(db_session, clinic_id) == 0
    assert (await client.get(f"{API}/leads/{lead['id']}", headers=headers)).json()["stage"] == "new"
    # The corrected name works, and the patient can be opened and listed.
    fixed = await _convert(client, headers, lead["id"], first_name=" Amit ", last_name="Rao")
    assert fixed.status_code == 200, fixed.text
    assert (await client.get(f"{API}/patients/{fixed.json()['patient_id']}", headers=headers)).status_code == 200
    listed = await client.get(f"{API}/patients", headers=headers)
    assert [(p["first_name"], p["last_name"]) for p in listed.json()["data"]] == [("Amit", "Rao")]


@pytest.mark.asyncio
@pytest.mark.parametrize("first,last", [("", "Rao"), ("   ", "Rao"), ("Amit", "(knee)"), ("अमित", "Rao"), ("x" * 101, "Rao")])
async def test_a_typed_name_is_checked_too(client: AsyncClient, db_session, first, last):
    clinic_id, headers, _ = await register(client)
    lead = await _lead(client, headers)
    res = await _convert(client, headers, lead["id"], first_name=first, last_name=last)
    assert res.status_code == 400, res.text
    assert await _patient_count(db_session, clinic_id) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name,first,last",
    [("Asha", "Asha", ""), ("Asha Devi Rao", "Asha", "Devi Rao"), ("Asha  Rao", "Asha", "Rao"), ("Dr. A. D'Souza-Rao", "Dr.", "A. D'Souza-Rao")],
)
async def test_an_old_page_that_sends_no_name_works_as_before(client: AsyncClient, name, first, last):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers, name=name)
    res = await _convert(client, headers, lead["id"])
    assert res.status_code == 200, res.text
    patient = (await client.get(f"{API}/patients/{res.json()['patient_id']}", headers=headers)).json()["data"]
    assert (patient["first_name"], patient["last_name"]) == (first, last)


# --- BT-B6, BT-D6: once is once --------------------------------------------------------------------

@pytest.mark.asyncio
async def test_converting_again_says_so_in_plain_words(client: AsyncClient):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers)
    patient_id = (await _convert(client, headers, lead["id"])).json()["patient_id"]
    again = await _convert(client, headers, lead["id"])
    assert again.status_code == 400
    assert _message(again) == "Lead Person is already a patient."
    assert again.json()["detail"]["code"] == "LEAD_ALREADY_CONVERTED"
    assert again.json()["detail"]["patient_id"] == patient_id
    assert not UUID_TEXT.search(_message(again))


@pytest.mark.asyncio
async def test_two_people_converting_at_once_make_one_patient(client: AsyncClient, db_session, sessionmaker):
    clinic_id, headers, _ = await register(client)
    lead_id = uuid.UUID((await _lead(client, headers))["id"])

    async def convert():
        async with sessionmaker() as session:  # each person has an own connection
            service = LeadService(LeadRepository(session), PatientRepository(session), UserRepository(session))
            _, patient = await service.convert_lead_to_patient(clinic_id, lead_id, age=30)
            return patient.id

    results = await asyncio.gather(*(convert() for _ in range(5)), return_exceptions=True)
    made = [r for r in results if isinstance(r, uuid.UUID)]
    refused = [r for r in results if isinstance(r, LeadAlreadyConvertedError)]
    assert (len(made), len(refused)) == (1, 4), results
    assert {r.patient_id for r in refused} == set(made)
    assert await _patient_count(db_session, clinic_id) == 1


@pytest.mark.asyncio
async def test_not_found_and_wrong_staff_member_have_no_ids(client: AsyncClient):
    _, headers, _ = await register(client)
    lead = await _lead(client, headers)
    for res in (
        await client.get(f"{API}/leads/{uuid.uuid4()}", headers=headers),
        await _convert(client, headers, uuid.uuid4()),
        await client.patch(f"{API}/leads/{lead['id']}", json={"assigned_to": str(uuid.uuid4())}, headers=headers),
        await client.post(f"{API}/leads", json={"name": "A", "phone": "9811111111", "assigned_to": str(uuid.uuid4())}, headers=headers),
    ):
        assert res.status_code in (400, 404)
        assert not UUID_TEXT.search(_message(res)), _message(res)
