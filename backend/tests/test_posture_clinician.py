"""
Posture report clinician (L-POS issue 3, 10 Dec 2026).

The clinician on a report ("Assessed by", "Screened by") is the clinic's doctor
as set in CRM Settings, not something typed on the form: the box was empty on
nearly every report. The form field is still accepted (an old client may send
it) but its value is ignored. "confirmedBy", who confirmed the landmarks, is
the real name of the signed-in user, not the doctor: that is the audit trail.
"""

from __future__ import annotations

import io

import pytest
from httpx import AsyncClient
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership
from app.models.posture_session import PostureSession
from app.models.user import User
from tests.test_posture_patient_link import BASE, _post_report, ctx  # noqa: F401  (fixture)

pytestmark = pytest.mark.asyncio


async def _saved(db: AsyncSession, report_id: str) -> dict:
    db.expire_all()
    row = (await db.execute(select(PostureSession).where(PostureSession.report_id == report_id))).scalar_one()
    return row.report_json


async def test_clinician_is_the_settings_doctor_whatever_the_client_sends(
    client: AsyncClient, db_session: AsyncSession, ctx
):
    headers, clinic, patient = ctx
    clinic.display_doctor_name = "Dr. Settings Doctor"
    await db_session.commit()
    patient_id = patient.id  # read before _saved expires the session

    # _post_report sends clinician_name="Dr Test"; try other values too.
    for typed in ("Dr Test", "Someone Else", "", "NA", "x" * 300):
        response = await _post_report(client, headers, patient_id, clinician_name=typed)
        assert response.status_code == 200, response.text
        report = response.json()
        assert report["patient"]["clinician"] == "Dr. Settings Doctor", typed
        assert (await _saved(db_session, report["reportId"]))["patient"]["clinician"] == "Dr. Settings Doctor"


async def test_old_client_that_sends_no_clinician_field_still_works(
    client: AsyncClient, db_session: AsyncSession, ctx
):
    headers, clinic, patient = ctx
    clinic.display_doctor_name = "Dr. Settings Doctor"
    await db_session.commit()
    from tests.test_posture_patient_link import _report_request

    req = _report_request()
    req["data"].pop("clinician_name")
    req["data"]["patient_id"] = str(patient.id)
    response = await client.post(f"{BASE}/report", headers=headers, data=req["data"], files=req["files"])
    assert response.status_code == 200, response.text
    assert response.json()["patient"]["clinician"] == "Dr. Settings Doctor"


async def test_empty_settings_doctor_falls_back_to_the_owner_admin(
    client: AsyncClient, db_session: AsyncSession, ctx
):
    headers, clinic, patient = ctx
    clinic.display_doctor_name = None
    await db_session.commit()
    response = await _post_report(client, headers, patient.id, clinician_name="Typed Name")
    assert response.status_code == 200, response.text
    # make_user creates the clinic's one admin, "Posture User".
    assert response.json()["patient"]["clinician"] == "Posture User"


async def test_blank_settings_doctor_also_falls_back_to_the_owner_admin(
    client: AsyncClient, db_session: AsyncSession, ctx
):
    headers, clinic, patient = ctx
    clinic.display_doctor_name = "   "
    await db_session.commit()
    response = await _post_report(client, headers, patient.id)
    assert response.json()["patient"]["clinician"] == "Posture User"


async def test_confirmed_by_is_the_signed_in_user_not_the_doctor(
    client: AsyncClient, db_session: AsyncSession, ctx
):
    headers, clinic, patient = ctx
    clinic.display_doctor_name = "Dr. Settings Doctor"
    member = (await db_session.execute(select(Membership).where(Membership.clinic_id == clinic.id))).scalars().first()
    user = await db_session.get(User, member.user_id)
    user.first_name, user.last_name = "Meera", "Joshi"
    await db_session.commit()

    response = await _post_report(client, headers, patient.id, clinician_name="Typed Name")
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["patient"]["clinician"] == "Dr. Settings Doctor"
    assert report["landmarkReview"]["confirmedBy"] == "Meera Joshi"
    assert (await _saved(db_session, report["reportId"]))["landmarkReview"]["confirmedBy"] == "Meera Joshi"


async def test_pdf_and_listing_show_the_settings_doctor(client: AsyncClient, db_session: AsyncSession, ctx):
    headers, clinic, patient = ctx
    clinic.display_doctor_name = "Dr. Settings Doctor"
    await db_session.commit()
    report = (await _post_report(client, headers, patient.id, clinician_name="Typed Name")).json()
    rid = report["reportId"]

    pdf = await client.get(f"{BASE}/reports/{rid}/pdf", headers=headers)
    assert pdf.status_code == 200
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
    assert "Dr. Settings Doctor" in text
    assert "Typed Name" not in text

    listing = (await client.get(f"{BASE}/patients/{patient.id}/reports", headers=headers)).json()["reports"]
    assert listing[0]["clinician"] == "Dr. Settings Doctor"


async def test_old_saved_reports_keep_the_name_they_had(client: AsyncClient, db_session: AsyncSession, ctx):
    """No backfill: a report saved with a typed name still shows that name."""
    headers, clinic, patient = ctx
    clinic.display_doctor_name = "Dr. Settings Doctor"
    await db_session.commit()
    patient_id = patient.id
    report = (await _post_report(client, headers, patient_id)).json()
    rid = report["reportId"]
    db_session.expire_all()
    row = (await db_session.execute(select(PostureSession).where(PostureSession.report_id == rid))).scalar_one()
    old = dict(row.report_json)
    old["patient"] = {**old["patient"], "clinician": "Dr. Old Typed"}
    row.report_json = old
    await db_session.commit()

    opened = (await client.get(f"{BASE}/reports/{rid}", headers=headers)).json()
    assert opened["patient"]["clinician"] == "Dr. Old Typed"
    listing = (await client.get(f"{BASE}/patients/{patient_id}/reports", headers=headers)).json()["reports"]
    assert listing[0]["clinician"] == "Dr. Old Typed"
