"""BT-D10.notes: a session with only spaces is not saved; old rows stay readable."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.models.treatment import TreatmentSession
from tests.test_access_areas import make, patient
from tests.test_l2_security import API, register

def _body(pid, uid, **extra):
    return {"patient_id": pid, "therapist_id": uid, "treatment": "IFT 15 min",
            "treatment_date": datetime.now(timezone.utc).isoformat(), **extra}


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["   ", "", "\n\t "])
async def test_only_spaces_is_refused(client, text):
    _, admin, _ = await register(client)
    uid, therapist = await make(client, admin, "therapist")
    pid = await patient(client, admin)
    res = await client.post(f"{API}/treatments", headers=therapist, json=_body(pid, uid, treatment=text))
    assert res.status_code == 422 and "Write what was done in this session." in res.text

    made = await client.post(f"{API}/treatments", headers=therapist, json=_body(pid, uid, treatment="  IFT  ", notes="  ", home_advice=" walk "))
    assert made.status_code == 201, made.text
    row = made.json()
    assert (row["treatment"], row["notes"], row["home_advice"]) == ("IFT", None, "walk")
    for bad in (text, None):
        res = await client.patch(f"{API}/treatments/{row['id']}", headers=therapist, json={"treatment": bad})
        assert res.status_code == 422
    res = await client.patch(f"{API}/treatments/{row['id']}", headers=therapist, json={"pain_score": 4})
    assert res.status_code == 200 and res.json()["treatment"] == "IFT"


@pytest.mark.asyncio
async def test_an_old_session_with_only_spaces_is_still_listed(client, db_session):
    _, admin, _ = await register(client)
    uid, therapist = await make(client, admin, "therapist")
    pid = await patient(client, admin)
    made = await client.post(f"{API}/treatments", headers=therapist, json=_body(pid, uid))
    row = await db_session.scalar(select(TreatmentSession).where(TreatmentSession.id == uuid.UUID(made.json()["id"])))
    row.treatment, row.notes = "   ", " "
    await db_session.commit()
    res = await client.get(f"{API}/treatments?patient_id={pid}", headers=therapist)
    assert res.status_code == 200 and res.json()["items"][0]["treatment"] == "   "
