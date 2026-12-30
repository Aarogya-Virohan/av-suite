"""BT-B12.notes: rows saved at the same moment do not repeat or vanish between two pages."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.enums.shared import Specialty
from app.models.treatment import SoapAssessment, TreatmentSession
from tests.test_access_areas import make, patient
from tests.test_l2_security import API, register


@pytest.mark.asyncio
async def test_pages_hold_every_row_once(client, db_session):
    _, admin, _ = await register(client)
    uid, therapist = await make(client, admin, "therapist")
    pid = await patient(client, admin)
    clinic_id = uuid.UUID((await client.get(f"{API}/patients/{pid}", headers=admin)).json()["data"]["clinic_id"])
    same = datetime(2026, 12, 1, tzinfo=timezone.utc)
    common = dict(clinic_id=clinic_id, patient_id=uuid.UUID(pid), therapist_id=uuid.UUID(uid), created_at=same)
    db_session.add_all([TreatmentSession(treatment="IFT", treatment_date=same, **common) for _ in range(30)])
    db_session.add_all([SoapAssessment(specialty=Specialty.PHYSIOTHERAPY, form_data={}, **common) for _ in range(30)])
    await db_session.commit()
    for path in ("treatments", "assessments"):
        rows = []
        for offset in range(0, 30, 7):
            res = await client.get(f"{API}/{path}?patient_id={pid}&limit=7&offset={offset}", headers=therapist)
            rows += [r["id"] for r in res.json()["items"]]
        assert rows == sorted(set(rows)) and len(rows) == 30, path
