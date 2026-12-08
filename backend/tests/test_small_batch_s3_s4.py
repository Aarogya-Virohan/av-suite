"""S3: a leads CSV export is audited with every filter that was on.
S4: approving a booking request follows the patient age / date of birth rule."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.core import timezone as clinic_time
from app.core.config import settings
from app.models.audit import AuditLog
from app.models.booking import AppointmentRequest
from app.models.patient import Patient
from tests.test_l2_security import register, staff
from tests.test_n23_age_on_convert_and_approve import _booking, _patients

API = settings.API_V1_PREFIX


async def _key_export(client, headers) -> dict:
    res = await client.get(f"{API}/audit", params={"view": "key"}, headers=headers)
    assert res.status_code == 200, res.text
    return next(r for r in res.json()["data"] if r["action"] == "export" and r["entity_type"] == "lead")


# --- S3 ----------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lead_export_row_keeps_every_filter_and_names_the_assignee(client):
    _, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    filters = {
        "search": "knee", "stage": "qualified", "source": "social_media", "assigned_to": therapist,
        "start_date": "2026-12-01", "end_date": "2026-12-05",
    }
    res = await client.post(
        f"{API}/leads/export-log", json={"row_count": 2, **filters, "search": "  knee "}, headers=headers
    )
    assert res.status_code == 200, res.text
    row = await _key_export(client, headers)
    assert row["details"] == {"row_count": 2, "filters": filters}
    assert row["context"]["names"][therapist]


@pytest.mark.asyncio
async def test_lead_export_row_leaves_out_filters_that_were_off(client):
    _, headers, _ = await register(client)
    res = await client.post(
        f"{API}/leads/export-log", json={"row_count": 1, "search": "   ", "stage": "new", "source": None}, headers=headers
    )
    assert res.status_code == 200, res.text
    assert (await _key_export(client, headers))["details"] == {"row_count": 1, "filters": {"stage": "new"}}


@pytest.mark.asyncio
async def test_lead_export_log_does_not_name_another_clinics_person(client):
    _, other_headers, _ = await register(client)
    outsider = (await staff(client, other_headers)).json()["data"]["id"]
    _, headers, _ = await register(client)
    res = await client.post(f"{API}/leads/export-log", json={"row_count": 1, "assigned_to": outsider}, headers=headers)
    assert res.status_code == 200, res.text
    assert outsider not in (await _key_export(client, headers))["context"]["names"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad", [{"stage": "hot"}, {"source": "radio"}, {"assigned_to": "me"}, {"start_date": "2026-02-30"}]
)
async def test_lead_export_log_refuses_unknown_filter_values(client, db_session, bad):
    clinic_id, headers, _ = await register(client)
    res = await client.post(f"{API}/leads/export-log", json={"row_count": 1, **bad}, headers=headers)
    assert res.status_code == 422, res.text
    rows = await db_session.scalars(
        select(AuditLog).where(AuditLog.clinic_id == uuid.UUID(str(clinic_id)), AuditLog.action == "export")
    )
    assert rows.all() == []


# --- S4 ----------------------------------------------------------------------------------------


async def _approve(client, headers, request_id, therapist, **extra):
    return await client.post(
        f"{API}/appointment-requests/{request_id}/approve", json={"therapist_id": therapist, "create_new": True, **extra}, headers=headers
    )


async def _status(db, request_id) -> str:
    row = await db.scalar(
        select(AppointmentRequest).where(AppointmentRequest.id == uuid.UUID(request_id))
        .execution_options(populate_existing=True)
    )
    return str(row.status)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body,message",
    [
        ({"date_of_birth": "2999-01-01"}, "Date of birth cannot be in the future"),
        ({"date_of_birth": "1800-01-01"}, "Date of birth is not valid"),
        ({"date_of_birth": "1990-02-30"}, "Enter a valid date of birth"),
        ({"date_of_birth": "soon"}, "Enter a valid date of birth"),
        ({"date_of_birth": 19900101}, "Enter a valid date of birth"),
        ({"date_of_birth": "2999-01-01", "age": 30}, "Date of birth cannot be in the future"),
        ({"age": 131}, "Age must be between 0 and 130"),
        ({"age": -1}, "Age must be between 0 and 130"),
    ],
)
async def test_approve_refuses_a_bad_age_or_dob_and_leaves_nothing(client, db_session, body, message):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    request_id = await _booking(db_session, clinic_id)
    before = await _patients(db_session, clinic_id)
    res = await _approve(client, headers, request_id, therapist, **body)
    assert res.status_code == 422, res.text
    assert res.json()["detail"][0]["msg"] == f"Value error, {message}"
    assert await _patients(db_session, clinic_id) == before
    assert await _status(db_session, request_id) == "pending"


@pytest.mark.asyncio
async def test_approve_compares_the_date_of_birth_with_today_in_india(client, db_session, monkeypatch):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    first = await _booking(db_session, clinic_id)
    # 02:30 IST on 3 December: still 2 December in UTC.
    monkeypatch.setattr(clinic_time, "utc_now", lambda: datetime(2026, 12, 2, 21, 0, tzinfo=timezone.utc))
    assert (await _approve(client, headers, first, therapist, date_of_birth="2026-12-04")).status_code == 422
    res = await _approve(client, headers, first, therapist, date_of_birth="2026-12-03")
    assert res.status_code == 200, res.text


@pytest.mark.asyncio
async def test_a_request_age_above_the_patient_limit_is_asked_again(client, db_session):
    clinic_id, headers, _ = await register(client)
    therapist = (await staff(client, headers)).json()["data"]["id"]
    request_id = await _booking(db_session, clinic_id, age=145)  # the public form allows up to 150
    before = await _patients(db_session, clinic_id)
    res = await _approve(client, headers, request_id, therapist)
    assert res.status_code == 400
    assert "Age or date of birth is required" in res.text
    assert await _patients(db_session, clinic_id) == before
    res = await _approve(client, headers, request_id, therapist, date_of_birth="1950-01-01")
    assert res.status_code == 200, res.text
    patient = await db_session.get(Patient, uuid.UUID(res.json()["data"]["patient_id"]))
    assert patient.age != 145
