"""GET /psychosocial/assignments?patient_id=...: the links of one patient (send-only staff).

Staff who can send screeners but cannot see results read this list on the patient page.
The rows carry status only; the response keys are pinned so a score can never be added
to them by accident.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.user import User
from app.schemas.psychosocial import SentLinkOut
from tests.screening.conftest import API, entitle, make_patient, set_overrides
from tests.screening.test_api import assign

pytestmark = pytest.mark.asyncio

URL = f"{API}/psychosocial/assignments"
# Exactly what staff may read about a link. No score, answer or flag key belongs here.
SENT_LINK_KEYS = {
    "id", "patient_id", "patient_name", "screeners", "status",
    "sent_at", "expires_at", "sent_by_name", "can_cancel",
}


async def test_sent_link_keys_are_pinned():
    assert set(SentLinkOut.model_fields) == SENT_LINK_KEYS


async def test_only_that_patients_links_and_the_right_total(client, db_session, env, therapist_auth_headers):
    one = await make_patient(db_session, env["clinic"].id, "One")
    two = await make_patient(db_session, env["clinic"].id, "Two")
    for instrument in ("phq9", "gad7"):  # one open link per screener, so two different ones
        assert (await assign(client, therapist_auth_headers, one.id, [instrument])).status_code in (200, 201)
    assert (await assign(client, therapist_auth_headers, two.id, ["phq9"])).status_code in (200, 201)

    res = await client.get(URL, params={"patient_id": str(one.id)}, headers=therapist_auth_headers)
    assert res.status_code == 200
    body = res.json()
    assert {r["patient_id"] for r in body["data"]} == {str(one.id)}
    assert len(body["data"]) == 2 and body["meta"]["total"] == 2

    paged = await client.get(URL, params={"patient_id": str(one.id), "page_size": 1}, headers=therapist_auth_headers)
    assert len(paged.json()["data"]) == 1 and paged.json()["meta"]["total"] == 2

    everyone = await client.get(URL, headers=therapist_auth_headers)
    assert everyone.json()["meta"]["total"] >= 3


async def test_patient_filter_works_with_status(client, db_session, env, therapist_auth_headers):
    patient = await make_patient(db_session, env["clinic"].id)
    first = await assign(client, therapist_auth_headers, patient.id, ["phq9"])
    await assign(client, therapist_auth_headers, patient.id, ["gad7"])
    cancel = await client.post(
        f"{API}/psychosocial/assignments/{first.json()['data']['assignment']['id']}/cancel", headers=therapist_auth_headers
    )
    assert cancel.status_code == 200

    cancelled = await client.get(
        URL, params={"patient_id": str(patient.id), "status": "cancelled"}, headers=therapist_auth_headers
    )
    assert [r["status"] for r in cancelled.json()["data"]] == ["cancelled"]
    assert cancelled.json()["meta"]["total"] == 1
    pending = await client.get(
        URL, params={"patient_id": str(patient.id), "status": "pending"}, headers=therapist_auth_headers
    )
    assert [r["status"] for r in pending.json()["data"]] == ["pending"]


async def test_another_clinics_patient_gives_an_empty_list(client, db_session, env, therapist_auth_headers):
    patient = await make_patient(db_session, env["clinic"].id)
    assert (await assign(client, therapist_auth_headers, patient.id, ["phq9"])).status_code in (200, 201)

    email = f"iso_{uuid.uuid4().hex[:8]}@test.com"
    reg = await client.post(
        f"{API}/auth/register",
        json={"clinic_name": "Other", "email": email, "password": "password123", "first_name": "O", "last_name": "C"},
    )
    other_headers = {"Authorization": f"Bearer {reg.json()['data']['access_token']}"}
    other_admin = await db_session.scalar(select(User).where(User.email == email))
    await entitle(db_session, other_admin.clinic_id)
    await set_overrides(db_session, other_admin.clinic_id, other_admin.id, {"screening.assign": "all"})

    res = await client.get(URL, params={"patient_id": str(patient.id)}, headers=other_headers)
    assert res.status_code == 200
    assert res.json()["data"] == [] and res.json()["meta"]["total"] == 0


async def test_send_only_staff_see_status_rows_and_nothing_clinical(client, db_session, env, therapist_auth_headers):
    patient = await make_patient(db_session, env["clinic"].id)
    assert (await assign(client, therapist_auth_headers, patient.id, ["phq9"])).status_code in (200, 201)
    # Can send, cannot see results.
    await set_overrides(db_session, env["clinic"].id, env["therapist"].id, {"screening.assign": "all"})

    denied = await client.get(f"{API}/patients/{patient.id}/psychosocial/sessions", headers=therapist_auth_headers)
    assert denied.status_code == 403

    res = await client.get(URL, params={"patient_id": str(patient.id)}, headers=therapist_auth_headers)
    assert res.status_code == 200
    rows = res.json()["data"]
    assert len(rows) == 1
    assert set(rows[0]) == SENT_LINK_KEYS
    assert rows[0]["screeners"] == ["PHQ-9"] and rows[0]["status"] == "pending"


async def test_patient_id_must_be_a_uuid(client, env, therapist_auth_headers):
    res = await client.get(URL, params={"patient_id": "not-an-id"}, headers=therapist_auth_headers)
    assert res.status_code == 422
