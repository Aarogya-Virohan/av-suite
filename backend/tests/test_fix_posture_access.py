"""LIVE-A1: the posture routes that list or name patients also need Patients access."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token
from app.enums.permission import CapabilityScope
from app.enums.user import UserRole
from app.models.user_permission import UserPermission
from tests.test_posture_auth import make_user
from tests.test_posture_patient_link import BASE, _clinic_for, _patient, _post_report

pytestmark = pytest.mark.asyncio


async def _user(db: AsyncSession, role: UserRole, patients: CapabilityScope | None) -> dict[str, str]:
    """Posture Analysis on; Patients on, off (a stored none) or never given (None)."""
    headers = await make_user(db, role=role, posture_create=CapabilityScope.ALL)
    if patients is not None:
        claims = decode_token(headers["Authorization"].split()[1])
        db.add(UserPermission(
            user_id=uuid.UUID(str(claims["sub"])), clinic_id=uuid.UUID(str(claims["clinic_id"])),
            capability_key="patients.view", scope=patients,
        ))
        await db.commit()
    return headers


@pytest.mark.parametrize("role, patients", [
    (UserRole.THERAPIST, None), (UserRole.FRONT_DESK, None),
    (UserRole.THERAPIST, CapabilityScope.NONE), (UserRole.ADMIN, CapabilityScope.NONE),
])
async def test_without_patients_access_nothing_names_a_patient(
    client: AsyncClient, db_session: AsyncSession, role, patients
):
    headers = await _user(db_session, role, patients)
    clinic = await _clinic_for(db_session, headers)
    patient = await _patient(db_session, clinic, number=1, first="Hidden", last="Person")
    pid = patient.id

    answers = [
        await client.get(f"{BASE}/patients", headers=headers),
        await client.get(f"{BASE}/patients?search=hidden", headers=headers),
        await client.get(f"{BASE}/patients/{pid}", headers=headers),
        await client.get(f"{BASE}/patients/{pid}/reports", headers=headers),
        await client.get(f"{BASE}/reports/PT-20261230-AAAAAAAA", headers=headers),
        await client.get(f"{BASE}/reports/PT-20261230-AAAAAAAA/pdf", headers=headers),
        await client.post(f"{BASE}/report/pdf", headers=headers, json={"reportId": "PT-20261230-AAAAAAAA"}),
        await _post_report(client, headers, pid),
    ]
    assert [a.status_code for a in answers] == [403] * len(answers)
    assert all("Hidden" not in a.text for a in answers)


@pytest.mark.parametrize("role", [UserRole.THERAPIST, UserRole.FRONT_DESK, UserRole.ADMIN])
async def test_with_patients_access_the_check_works_as_before(
    client: AsyncClient, db_session: AsyncSession, role
):
    scope = None if role == UserRole.ADMIN else CapabilityScope.ALL
    headers = await _user(db_session, role, scope)
    clinic = await _clinic_for(db_session, headers)
    patient = await _patient(db_session, clinic, number=1)

    listed = await client.get(f"{BASE}/patients", headers=headers)
    assert [p["name"] for p in listed.json()["patients"]] == ["Asha Rao"]
    report = await _post_report(client, headers, patient.id)
    assert report.status_code == 200, report.text
    rid = report.json()["reportId"]
    assert (await client.get(f"{BASE}/reports/{rid}", headers=headers)).status_code == 200
    pdf = await client.post(f"{BASE}/report/pdf", headers=headers, json={"reportId": rid})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
