"""L-FORM issue 8: age and date of birth must agree, everywhere, and every screen
shows the same age (from the date of birth when there is one)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.core.config import settings
from app.core.timezone import clinic_today
from app.models.patient import Patient
from app.schemas.age_dob import (
    AGE_DOB_MISMATCH,
    AgeOrDob,
    RequiredAgeOrDob,
    age_from_dob,
    current_age,
    dob_matches_age,
)
from app.schemas.patient import PatientCreate, PatientUpdate
from tests.test_l2_security import register, staff
from tests.test_n23_age_on_convert_and_approve import _booking, _lead, _patients
from tests.test_patient_form import add_patient, form, send

API = settings.API_V1_PREFIX
MESSAGE = "Age and date of birth do not match."


def years_ago(years: int, extra_days: int = 0) -> str:
    """A date of birth that makes someone exactly `years` old today, or a little more."""
    today = clinic_today()
    return (date(today.year - years, today.month, today.day if not (today.month == 2 and today.day == 29) else 28) - timedelta(days=extra_days)).isoformat()


# --- the one rule -------------------------------------------------------------


def test_the_message_is_the_one_sir_asked_for():
    assert AGE_DOB_MISMATCH == MESSAGE


def test_age_from_a_date_of_birth():
    today = date(2026, 12, 9)
    assert age_from_dob(date(2006, 12, 9), today) == 20  # birthday today
    assert age_from_dob(date(2006, 12, 10), today) == 19  # tomorrow
    assert age_from_dob(date(2021, 1, 1), today) == 5
    assert age_from_dob(date(2026, 12, 9), today) == 0
    assert age_from_dob(date(2028, 1, 1), today) is None  # not born yet


def test_the_age_everyone_shows():
    today = date(2026, 12, 9)
    assert current_age(19, date(2021, 1, 1), today) == 5  # the date of birth wins
    assert current_age(34, None, today) == 34  # else the stored age
    assert current_age(None, date(1990, 5, 1), today) == 36
    assert current_age(None, None, today) is None
    assert current_age(0, None, today) == 0


@pytest.mark.parametrize(
    "age, dob, ok",
    [
        (20, date(2006, 12, 9), True),
        (19, date(2006, 12, 9), True),  # one year apart is fine
        (21, date(2006, 12, 9), True),
        (18, date(2006, 12, 9), False),
        (22, date(2006, 12, 9), False),
        (19, date(2021, 1, 1), False),  # the bug: typed 19, picked 2021
        (None, date(2021, 1, 1), True),
        (19, None, True),
    ],
)
def test_one_year_of_difference_is_allowed(age, dob, ok):
    assert dob_matches_age(age, dob, date(2026, 12, 9)) is ok


@pytest.mark.parametrize("model", [AgeOrDob, RequiredAgeOrDob])
def test_the_shared_model_refuses_a_mismatch(model):
    with pytest.raises(ValidationError, match=MESSAGE):
        model(age=19, date_of_birth=years_ago(5))
    assert model(age=19, date_of_birth=years_ago(19)).age == 19
    assert model(age=19, date_of_birth=years_ago(20, 40)).age == 19
    assert model(age=None, date_of_birth=years_ago(5)).date_of_birth is not None


def test_patient_schemas_use_it():
    base = {"first_name": "A", "last_name": "B", "phone": "+919876501234"}
    with pytest.raises(ValidationError, match=MESSAGE):
        PatientCreate(**base, age=19, date_of_birth=years_ago(5))
    with pytest.raises(ValidationError, match=MESSAGE):
        PatientUpdate(age=19, date_of_birth=years_ago(5))
    assert PatientUpdate(age=19).age == 19  # alone, the server compares with what is stored


# --- every way in ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_patient_refuses_a_mismatch(client, db_session):
    clinic_id, headers, _ = await register(client)
    body = {"first_name": "Ravi", "last_name": "Verma", "phone": "+919876501234"}
    bad = await client.post(f"{API}/patients", json={**body, "age": 19, "date_of_birth": years_ago(5)}, headers=headers)
    assert bad.status_code == 422 and MESSAGE in bad.text
    assert await _patients(db_session, clinic_id) == 0
    for extra in ({"age": 19, "date_of_birth": years_ago(19)}, {"age": 19}, {"date_of_birth": years_ago(19)}):
        ok = await client.post(f"{API}/patients", json={**body, **extra}, headers=headers)
        assert ok.status_code == 201, ok.text


@pytest.mark.asyncio
async def test_edit_patient_compares_with_what_is_stored(client, db_session):
    _, headers, _ = await register(client)
    patient = await add_patient(client, headers, age=19, date_of_birth=years_ago(19))
    url = f"{API}/patients/{patient['id']}"
    only_age = await client.patch(url, json={"age": 40}, headers=headers)
    assert only_age.status_code == 422 and MESSAGE in only_age.text
    only_dob = await client.patch(url, json={"date_of_birth": years_ago(5)}, headers=headers)
    assert only_dob.status_code == 422 and MESSAGE in only_dob.text
    both = await client.patch(url, json={"age": 5, "date_of_birth": years_ago(5)}, headers=headers)
    assert both.status_code == 200, both.text
    both_wrong = await client.patch(url, json={"age": 19, "date_of_birth": years_ago(5)}, headers=headers)
    assert both_wrong.status_code == 422
    shown = (await client.get(url, headers=headers)).json()["data"]
    assert shown["date_of_birth"] == years_ago(5)


@pytest.mark.asyncio
async def test_an_old_mismatch_does_not_block_other_edits_and_shows_the_dob_age(client, db_session):
    clinic_id, headers, _ = await register(client)
    patient = await add_patient(client, headers, age=60)
    row = await db_session.get(Patient, uuid.UUID(patient["id"]))
    row.age, row.date_of_birth = 19, date.fromisoformat(years_ago(5))  # saved before the rule
    await db_session.commit()
    url = f"{API}/patients/{patient['id']}"
    assert (await client.patch(url, json={"chief_complaint": "Neck pain"}, headers=headers)).status_code == 200
    shown = (await client.get(url, headers=headers)).json()["data"]
    assert shown["age"] == 5  # not 19: the same age on every screen
    listed = (await client.get(f"{API}/patients", headers=headers)).json()
    assert "\"age\": 19" not in str(listed).replace("'", '"')


@pytest.mark.asyncio
async def test_a_patient_with_only_a_date_of_birth_shows_an_age(client):
    _, headers, _ = await register(client)
    patient = await add_patient(client, headers, age=None, date_of_birth=years_ago(34))
    shown = (await client.get(f"{API}/patients/{patient['id']}", headers=headers)).json()["data"]
    assert shown["age"] == 34


@pytest.mark.asyncio
async def test_the_public_form_refuses_a_mismatch(client, db_session):
    clinic_id, _, _ = await register(client)
    res = await send(client, clinic_id, form(age=19, date_of_birth=years_ago(5)))
    assert res.status_code == 422 and MESSAGE in res.text
    ok = await send(client, clinic_id, form(age=19, date_of_birth=years_ago(19)))
    assert ok.status_code == 201


@pytest.mark.asyncio
async def test_converting_a_lead_refuses_a_mismatch(client, db_session):
    clinic_id, headers, _ = await register(client)
    lead_id = await _lead(client, headers)
    res = await client.post(f"{API}/leads/{lead_id}/convert", json={"age": 19, "date_of_birth": years_ago(5)}, headers=headers)
    assert res.status_code == 422 and MESSAGE in res.text
    assert await _patients(db_session, clinic_id) == 0
    lead = await client.get(f"{API}/leads/{lead_id}", headers=headers)
    assert lead.json().get("data", lead.json())["stage"] == "qualified"


@pytest.mark.asyncio
async def test_accepting_a_request_refuses_a_mismatch_and_creates_nothing(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    # saved before the rule: age and date of birth disagree on the request itself
    old = await _booking(db_session, clinic_id, age=19, date_of_birth=years_ago(5))
    res = await client.post(f"{API}/appointment-requests/{old}/approve",
                            json={"therapist_id": therapist, "create_new": True}, headers=headers)
    assert res.status_code in (400, 422) and MESSAGE in res.text
    # staff add a date of birth that disagrees with the request's age
    aged = await _booking(db_session, clinic_id, age=40)
    res = await client.post(f"{API}/appointment-requests/{aged}/approve",
                            json={"therapist_id": therapist, "create_new": True, "date_of_birth": years_ago(5)}, headers=headers)
    assert res.status_code in (400, 422) and MESSAGE in res.text
    assert await _patients(db_session, clinic_id) == 0
    # staff type both, and they disagree
    res = await client.post(f"{API}/appointment-requests/{aged}/approve",
                            json={"therapist_id": therapist, "create_new": True, "age": 19, "date_of_birth": years_ago(5)}, headers=headers)
    assert res.status_code == 422 and MESSAGE in res.text
    ok = await client.post(f"{API}/appointment-requests/{aged}/approve",
                           json={"therapist_id": therapist, "create_new": True, "date_of_birth": years_ago(40)}, headers=headers)
    assert ok.status_code == 200, ok.text


@pytest.mark.asyncio
async def test_a_chosen_patient_is_not_given_a_date_of_birth_that_contradicts_their_age(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    patient = await add_patient(client, headers, age=60)
    request_id = (await send(client, clinic_id, form(age=None, date_of_birth=years_ago(5)))).json()["data"]["id"]
    res = await client.post(f"{API}/appointment-requests/{request_id}/approve",
                            json={"patient_id": patient["id"], "book_appointment": False}, headers=headers)
    assert res.status_code == 200, res.text
    row = await db_session.get(Patient, uuid.UUID(patient["id"]))
    await db_session.refresh(row)
    assert row.age == 60 and row.date_of_birth is None


# --- the same age on every screen -------------------------------------------------


def test_posture_picker_age(db_session):
    from app.services.posture_report_store import patient_age

    p = Patient(first_name="A", last_name="B", age=19, date_of_birth=date(2021, 1, 1))
    assert patient_age(p, date(2026, 12, 9)) == 5
    assert patient_age(Patient(first_name="A", last_name="B", age=34), date(2026, 12, 9)) == 34


def test_prescription_pdf_age():
    assert _age_text(age=19, dob=date(2021, 1, 1), on=date(2026, 12, 9)) == "5"
    assert _age_text(age=34, dob=None, on=date(2026, 12, 9)) == "34"


def _age_text(age, dob, on) -> str:
    import re

    from app.services.prescription_pdf import RxDoc, _patient_box

    doc = RxDoc(rx_id="1", clinic_name="C", physio_name="", patient_name="A B", patient_phone=None,
                patient_dob=dob, prescribed_on=None, physio_notes=None, patient_age=age)
    return re.search(r"(\d+) Y", _patient_box(doc, on)).group(1)


def test_psychosocial_report_age_line():
    from app.services.psychosocial_report import patient_detail_lines

    p = Patient(first_name="A", last_name="B", age=19, date_of_birth=date(2021, 1, 1), phone=None)
    assert patient_detail_lines(p, date(2026, 12, 9))[0] == "5 yrs"
    assert patient_detail_lines(Patient(first_name="A", last_name="B", age=34, phone=None), date(2026, 12, 9))[0] == "34 yrs"


# --- the read-only check Onkar runs on production --------------------------------


@pytest.mark.asyncio
async def test_the_production_check_lists_only_real_mismatches_and_changes_nothing(client, db_session):
    from pathlib import Path

    from sqlalchemy import text

    clinic_id, headers, _ = await register(client)
    same = await add_patient(client, headers, first_name="Same", age=19, date_of_birth=years_ago(19))
    near = await add_patient(client, headers, first_name="Near", age=19, date_of_birth=years_ago(20, 40))
    only_age = await add_patient(client, headers, first_name="Onlyage", age=40)
    wrong = await add_patient(client, headers, first_name="Wrong", age=60)
    row = await db_session.get(Patient, uuid.UUID(wrong["id"]))
    row.age, row.date_of_birth = 19, date.fromisoformat(years_ago(5))  # saved before the rule
    await db_session.commit()

    sql = Path(__file__).resolve().parents[1].joinpath("scripts", "age_dob_mismatch_readonly.sql").read_text()
    statements = [part for part in sql.split(";") if part.strip() and not all(l.strip().startswith("--") for l in part.strip().splitlines())]
    assert len(statements) == 1 and statements[0].lstrip().lower().lstrip("- \n").split()[0] != "update"
    for word in ("insert", "update", "delete", "drop", "alter", "truncate", "create"):
        assert f"{word} " not in "\n".join(l for l in sql.lower().splitlines() if not l.strip().startswith("--"))

    before = await db_session.scalar(select(func.count()).select_from(Patient))
    result = (await db_session.execute(text(sql))).mappings().all()
    ours = [r for r in result if r["patient"] == "Wrong Verma"]
    assert len(ours) == 1
    assert (ours[0]["saved_age"], ours[0]["age_from_date_of_birth"], ours[0]["years_apart"]) == (19, 5, 14)
    assert not [r for r in result if r["patient"].split()[0] in {"Same", "Near", "Onlyage"}]
    assert await db_session.scalar(select(func.count()).select_from(Patient)) == before
