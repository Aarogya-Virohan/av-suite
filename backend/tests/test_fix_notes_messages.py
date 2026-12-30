"""BT-D6.session: a refused session or note says why in plain words."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

import pytest

from tests.test_access_areas import make, patient
from tests.test_l2_security import API, register

ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}")


def _body(pid, uid, **extra):
    return {"patient_id": pid, "therapist_id": uid, "treatment": "IFT 15 min",
            "treatment_date": datetime.now(timezone.utc).isoformat(), **extra}


@pytest.mark.asyncio
async def test_removed_patient_gives_a_plain_sentence(client):
    _, admin, _ = await register(client)
    uid, therapist = await make(client, admin, "therapist")
    pid = await patient(client, admin)
    assert (await client.delete(f"{API}/patients/{pid}", headers=admin)).status_code == 200

    res = await client.post(f"{API}/treatments", headers=therapist, json=_body(pid, uid))
    assert res.status_code == 400
    assert res.json()["detail"] == "This patient is no longer in your patient list. Nothing was saved."
    res = await client.post(f"{API}/assessments", headers=therapist, json={"patient_id": pid, "specialty": "physiotherapy"})
    assert res.status_code == 400
    assert res.json()["detail"] == "This patient is no longer in your patient list. Nothing was saved."


@pytest.mark.asyncio
async def test_no_message_carries_an_id(client):
    _, admin, _ = await register(client)
    uid, therapist = await make(client, admin, "therapist")
    pid, ghost = await patient(client, admin), str(uuid.uuid4())
    answers = [
        await client.post(f"{API}/treatments", headers=therapist, json=_body(pid, ghost)),
        await client.post(f"{API}/treatments", headers=therapist, json=_body(pid, uid, appointment_id=ghost)),
        await client.get(f"{API}/treatments/{ghost}", headers=therapist),
        await client.get(f"{API}/assessments/{ghost}", headers=therapist),
        await client.patch(f"{API}/assessments/{ghost}", headers=therapist, json={"diagnosis": "x"}),
    ]
    assert [r.status_code for r in answers] == [400, 400, 404, 404, 404]
    for res in answers:
        assert not ID.search(res.text), res.text
