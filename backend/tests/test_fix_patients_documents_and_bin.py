"""Lane 3-PATIENTS: documents and Recycle Bin page by page, labels with only spaces."""

import uuid

import pytest
from sqlalchemy import select, text

from app.core.config import settings
from app.models.patient import Patient
from tests.test_fix_patients_read_and_input import made, register

pytestmark = pytest.mark.asyncio
V1 = settings.API_V1_PREFIX
N = 120


async def clinic_with_patient(client, db_session, name):
    headers, _ = await register(client, name)
    p = await made(client, headers)
    clinic_id = await db_session.scalar(select(Patient.clinic_id).where(Patient.id == uuid.UUID(p["id"])))
    await db_session.execute(text("update clinics set is_documents_enabled=true where id=:c"), {"c": clinic_id})
    await db_session.commit()
    return headers, p["id"], clinic_id


async def pages(client, url, headers, limit, **params):
    seen, total = [], None
    for _ in range(20):  # a server that ignores the offset must not hang the test
        res = await client.get(url, params={**params, "offset": len(seen), "limit": limit}, headers=headers)
        assert res.status_code == 200, res.text
        total = res.json()["total"]
        if not res.json()["items"]:
            return seen, total
        seen += [i["id"] for i in res.json()["items"]]
    return seen, total


async def test_every_document_is_reached_page_by_page(client, db_session):
    headers, pid, clinic_id = await clinic_with_patient(client, db_session, "Docs")
    # one moment for all rows: only the id keeps the order
    await db_session.execute(
        text(
            "insert into patient_documents(id,clinic_id,patient_id,file_url,file_type,label,category) "
            "select gen_random_uuid(),:c,:p,'https://x.invalid/'||x,'application/pdf','Doc '||x,'other' from generate_series(1,120) x"
        ),
        {"c": clinic_id, "p": uuid.UUID(pid)},
    )
    await db_session.commit()
    url = f"{V1}/patients/{pid}/documents"
    seen, total = await pages(client, url, headers, 50)
    assert (len(seen), len(set(seen)), total) == (N, N, N)
    # without a limit: as before
    assert len((await client.get(url, headers=headers)).json()["items"]) == 100


async def test_a_removed_document_leaves_the_list_and_the_count(client, db_session):
    headers, pid, _ = await clinic_with_patient(client, db_session, "Removed")
    body = {"patient_id": pid, "label": " MRI ", "file_type": "application/pdf", "category": "other", "file_url": "https://x.invalid/a", "notes": "  "}
    res = await client.post(f"{V1}/documents", json=body, headers=headers)
    assert res.status_code == 201, res.text
    doc = res.json()
    assert (doc["label"], doc["notes"]) == ("MRI", None)
    assert (await client.delete(f"{V1}/documents/{doc['id']}", headers=headers)).status_code == 204
    left = (await client.get(f"{V1}/patients/{pid}/documents", headers=headers)).json()
    assert (left["items"], left["total"]) == ([], 0)
    # still in the Recycle Bin, and back after Restore
    assert (await client.post(f"{V1}/recycle-bin/document/{doc['id']}/restore", headers=headers)).status_code == 200
    assert (await client.get(f"{V1}/patients/{pid}/documents", headers=headers)).json()["total"] == 1


async def test_a_label_of_only_spaces_is_refused_before_the_file_is_stored(client, db_session, monkeypatch):
    from app.core.storage import storage_client

    stored = []
    monkeypatch.setattr(storage_client, "upload_file", lambda *a, **k: stored.append(a))
    headers, pid, _ = await clinic_with_patient(client, db_session, "Label")
    url = f"{V1}/patients/{pid}/documents"

    async def upload(label, notes=""):
        return await client.post(
            url, data={"label": label, "category": "other", "notes": notes}, files={"file": ("a.pdf", b"%PDF", "application/pdf")}, headers=headers
        )

    res = await upload("   ")
    assert res.status_code == 422 and res.json()["detail"] == "Document label is required"
    assert stored == []
    res = await upload("  X-ray ", "   ")
    assert res.status_code == 201, res.text
    assert (res.json()["label"], res.json()["notes"]) == ("X-ray", None)
    doc = res.json()["id"]
    assert (await client.patch(f"{V1}/documents/{doc}", json={"label": "  "}, headers=headers)).status_code == 422
    assert (await client.patch(f"{V1}/documents/{doc}", json={"notes": "left knee"}, headers=headers)).json()["label"] == "X-ray"


async def test_the_recycle_bin_reaches_every_item_newest_first(client, db_session):
    headers, pid, clinic_id = await clinic_with_patient(client, db_session, "Bin")
    _, _, other = await clinic_with_patient(client, db_session, "BinOther")
    for c in (clinic_id, other):
        # two rows share every moment, and patients and leads are mixed in time
        await db_session.execute(
            text(
                "insert into patients(id,clinic_id,first_name,last_name,age,display_number,status,deleted_at) "
                "select gen_random_uuid(),:c,'Gone','P',30,1000+x,'active',now()-(x/2)*interval '1 minute' from generate_series(1,120) x"
            ),
            {"c": c},
        )
    await db_session.execute(
        text(
            "insert into leads(id,clinic_id,name,phone,stage,deleted_at) "
            "select gen_random_uuid(),:c,'Lead '||x,'+919812300001','new',now()-x*interval '1 minute' from generate_series(1,30) x"
        ),
        {"c": clinic_id},
    )
    await db_session.commit()
    url = f"{V1}/recycle-bin"
    seen, total = await pages(client, url, headers, 40)
    assert (len(seen), len(set(seen)), total) == (150, 150, 150)
    whole = (await client.get(url, params={"limit": 500}, headers=headers)).json()["items"]
    assert [i["id"] for i in whole] == seen
    times = [i["deleted_at"] for i in whole]
    assert times == sorted(times, reverse=True)
    leads, count = await pages(client, url, headers, 500, resource_type="leads")
    assert (len(leads), count) == (30, 30)
    # an old page sends no limit: 100 of each kind as before, now surely the newest
    old = (await client.get(url, headers=headers)).json()
    assert len(old["items"]) == 130 and old["items"][0]["deleted_at"] == times[0]
    assert (await client.get(url, params={"limit": 501}, headers=headers)).status_code == 422


async def test_a_removed_visit_is_named_by_its_day_and_time_not_its_id(client, db_session):
    headers, pid, clinic_id = await clinic_with_patient(client, db_session, "Visit")
    user_id = await db_session.scalar(text("select user_id from memberships where clinic_id=:c"), {"c": clinic_id})
    res = await client.post(
        f"{V1}/appointments",
        json={"patient_id": pid, "therapist_id": str(user_id), "scheduled_at": "2027-01-05T12:30:00Z", "duration_minutes": 30},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    assert (await client.delete(f"{V1}/appointments/{res.json()['id']}", headers=headers)).is_success
    items = (await client.get(f"{V1}/recycle-bin", params={"resource_type": "appointment"}, headers=headers)).json()["items"]
    assert [i["title"] for i in items] == ["Appointment on 5 Jan 2027, 06:00 PM"]
