"""LIVE-B8 and BT-B7.notes: who may change a SOAP draft, whose name it shows,
and two pages that save the same draft."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.treatment import SoapAssessment
from app.models.user import User
from tests.test_access_areas import make, patient
from tests.test_l2_security import API, register


async def _draft(client, headers, pid, **extra):
    res = await client.post(f"{API}/assessments", headers=headers, json={
        "patient_id": pid, "specialty": "physiotherapy", "form_data": {"subjective": "first", "pain_vas": 6}, **extra,
    })
    assert res.status_code == 201, res.text
    return res.json()


async def _patch(client, headers, note, **body):
    return await client.patch(f"{API}/assessments/{note['id']}", headers=headers, json=body)


async def _read(client, headers, note):
    return (await client.get(f"{API}/assessments/{note['id']}", headers=headers)).json()


def _refused(res):
    assert res.status_code == 403, res.text
    assert res.json()["detail"]["code"] == "NOT_THE_AUTHOR"


@pytest.fixture
async def clinic(client):
    _, admin, _ = await register(client)
    a_id, a = await make(client, admin, "therapist")
    b_id, b = await make(client, admin, "therapist")
    return {"admin": admin, "a": a, "a_id": a_id, "b": b, "b_id": b_id, "pid": await patient(client, admin)}


@pytest.mark.asyncio
async def test_only_the_author_changes_and_finishes_a_draft(client, clinic):
    note = await _draft(client, clinic["a"], clinic["pid"], therapist_id=clinic["a_id"])
    assert note["author_name"] == "Staff Member" and note["author_works_here"] is True and note["finished_by_name"] is None
    for other in (clinic["b"], clinic["admin"]):
        _refused(await _patch(client, other, note, form_data={"subjective": "changed"}))
        _refused(await _patch(client, other, note, finalized=True))
        # everybody with access still reads it
        read = await _read(client, other, note)
        assert read["form_data"]["subjective"] == "first" and read["finalized"] is False
    res = await _patch(client, clinic["a"], note, form_data={"subjective": "second"}, finalized=True)
    assert res.status_code == 200 and res.json()["finalized"] is True
    # a finished note never changes, not even for its author
    assert (await _patch(client, clinic["a"], note, diagnosis="x")).status_code == 400


@pytest.mark.asyncio
async def test_the_author_cannot_be_changed_or_invented(client, clinic):
    note = await _draft(client, clinic["a"], clinic["pid"], therapist_id=clinic["b_id"])
    assert note["therapist_id"] == clinic["a_id"]
    res = await _patch(client, clinic["a"], note, therapist_id=clinic["b_id"], diagnosis="LBP")
    assert res.status_code == 200 and res.json()["therapist_id"] == clinic["a_id"]
    # the page before this change sends no therapist_id while the user is still loading
    assert (await _draft(client, clinic["a"], clinic["pid"]))["therapist_id"] == clinic["a_id"]


@pytest.mark.asyncio
async def test_admin_finishes_the_note_of_an_author_who_left(client, clinic):
    note = await _draft(client, clinic["a"], clinic["pid"])
    assert (await client.delete(f"{API}/users/{clinic['a_id']}", headers=clinic["admin"])).status_code == 200
    read = await _read(client, clinic["admin"], note)
    assert read["author_name"] == "Staff Member" and read["author_works_here"] is False

    _refused(await _patch(client, clinic["b"], note, finalized=True))
    _refused(await _patch(client, clinic["admin"], note, form_data={"subjective": "silent change"}))
    res = await _patch(client, clinic["admin"], note, finalized=True)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["finalized"] is True and body["therapist_id"] == clinic["a_id"]
    assert body["author_name"] == "Staff Member" and body["finished_by_name"]
    assert body["form_data"]["subjective"] == "first" and body["form_data"]["pain_vas"] == 6
    [listed] = (await client.get(f"{API}/assessments?patient_id={clinic['pid']}", headers=clinic["b"])).json()["items"]
    assert (listed["author_name"], listed["finished_by_name"]) == (body["author_name"], body["finished_by_name"])


@pytest.mark.asyncio
async def test_the_name_of_who_finished_cannot_be_sent(client, clinic):
    fake = {"subjective": "x", "finished_by": clinic["b_id"]}
    note = await _draft(client, clinic["a"], clinic["pid"], form_data=fake)
    assert note["finished_by_name"] is None and "finished_by" not in note["form_data"]
    res = await _patch(client, clinic["a"], note, form_data=fake, finalized=True)
    assert res.json()["finished_by_name"] is None and "finished_by" not in res.json()["form_data"]


@pytest.mark.asyncio
async def test_old_rows_without_author_or_with_odd_data_stay_readable(client, clinic, db_session):
    note = await _draft(client, clinic["a"], clinic["pid"])
    row = await db_session.scalar(select(SoapAssessment).where(SoapAssessment.id == uuid.UUID(note["id"])))
    row.therapist_id, row.form_data = None, {"finished_by": "not an id", "old_key": 1}
    await db_session.commit()
    read = await _read(client, clinic["b"], note)
    assert read["author_name"] is None and read["finished_by_name"] is None and read["form_data"]["old_key"] == 1
    _refused(await _patch(client, clinic["b"], note, finalized=True))
    assert (await _patch(client, clinic["admin"], note, finalized=True)).json()["finished_by_name"]


@pytest.mark.asyncio
async def test_a_switched_off_account_counts_as_left(client, clinic, db_session):
    note = await _draft(client, clinic["a"], clinic["pid"])
    (await db_session.scalar(select(User).where(User.id == uuid.UUID(clinic["a_id"])))).is_active = False
    await db_session.commit()
    assert (await _patch(client, clinic["admin"], note, finalized=True)).status_code == 200


@pytest.mark.asyncio
async def test_another_clinic_sees_nothing(client, clinic):
    note = await _draft(client, clinic["a"], clinic["pid"])
    _, stranger, _ = await register(client)
    assert (await client.get(f"{API}/assessments/{note['id']}", headers=stranger)).status_code == 404
    assert (await _patch(client, stranger, note, finalized=True)).status_code == 404


@pytest.mark.asyncio
async def test_second_tab_does_not_overwrite_the_first(client, clinic):
    note = await _draft(client, clinic["a"], clinic["pid"])
    opened = note["updated_at"]
    first = await _patch(client, clinic["a"], note, form_data={"subjective": "tab 1"}, expected_updated_at=opened)
    assert first.status_code == 200, first.text
    second = await _patch(client, clinic["a"], note, form_data={"subjective": "tab 2"}, expected_updated_at=opened)
    assert second.status_code == 409
    assert second.json()["detail"] == {
        "code": "CHANGED_ELSEWHERE",
        "message": "Someone else changed this in the meantime. Reload to see the new version.",
    }
    assert (await _read(client, clinic["a"], note))["form_data"]["subjective"] == "tab 1"
    # own next save uses the new value; an old page sends none and works as before
    again = await _patch(client, clinic["a"], note, diagnosis="LBP", expected_updated_at=first.json()["updated_at"])
    assert again.status_code == 200
    assert (await _patch(client, clinic["a"], note, diagnosis="old page")).status_code == 200


@pytest.mark.asyncio
async def test_the_same_save_sent_again_is_no_conflict(client, clinic):
    note = await _draft(client, clinic["a"], clinic["pid"])
    body = dict(form_data={"subjective": "done"}, finalized=True, expected_updated_at=note["updated_at"])
    assert (await _patch(client, clinic["a"], note, **body)).status_code == 200
    assert (await _patch(client, clinic["a"], note, **body)).status_code == 200
    body["form_data"] = {"subjective": "other"}
    assert (await _patch(client, clinic["a"], note, **body)).status_code == 409
