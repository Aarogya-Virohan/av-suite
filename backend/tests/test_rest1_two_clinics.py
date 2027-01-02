"""REST-1 B1: who can be put on a visit, a treatment session or a lead is decided
by the membership of this clinic, not by the clinic the account was made in."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import delete, select, update

from app.models.membership import Membership
from app.models.user import User
from tests.test_access_areas import make
from tests.test_l2_security import API, register

VISIT_GONE = "This therapist is no longer part of your clinic."
SESSION_GONE = "This therapist is not in your clinic. Nothing was saved."
LEAD_GONE = "This staff member was not found. Choose another person."


async def _patient(client, headers):
    res = await client.post(f"{API}/patients", headers=headers,
                            json={"first_name": "Riya", "last_name": "Sharma", "age": 31})
    assert res.status_code == 201, res.text
    return res.json()["data"]["id"]


def _bodies(patient, person):
    return {
        "appointments": ({"patient_id": patient, "therapist_id": person, "scheduled_at": "2027-01-04T05:00:00Z",
                          "duration_minutes": 30}, "therapist_id", VISIT_GONE),
        "treatments": ({"patient_id": patient, "therapist_id": person, "treatment_date": "2026-12-04T05:00:00Z",
                        "treatment": "Mobilisation"}, "therapist_id", SESSION_GONE),
        "leads": ({"name": "Asha", "phone": "+919810000002", "assigned_to": person}, "assigned_to", LEAD_GONE),
    }


def _detail(res):
    body = res.json()
    return body.get("detail") or body.get("error", {}).get("message") or str(body)


@pytest.mark.asyncio
async def test_membership_decides_on_create_and_on_edit(client, db_session):
    home, home_owner, _ = await register(client, "Home")
    second, second_owner, _ = await register(client, "Second")
    third, third_owner, _ = await register(client, "Third")
    owner_id = str(await db_session.scalar(select(Membership.user_id).where(Membership.clinic_id == second)))
    home_owner_id = str(await db_session.scalar(select(Membership.user_id).where(Membership.clinic_id == home)))

    person = {}
    for name in ("both", "home_only", "second_only", "left_home", "inactive"):
        person[name], _ = await make(client, home_owner, "therapist")
    person["other_clinic"], _ = await make(client, third_owner, "therapist")
    ids = {name: uuid.UUID(value) for name, value in person.items()}
    for name in ("both", "second_only", "inactive"):
        db_session.add(Membership(user_id=ids[name], clinic_id=second, role="therapist"))
    # Their account still says "home"; they no longer work there.
    await db_session.execute(delete(Membership).where(
        Membership.clinic_id == home, Membership.user_id.in_([ids["second_only"], ids["left_home"]])))
    await db_session.execute(update(User).where(User.id == ids["inactive"]).values(is_active=False))
    await db_session.commit()

    may = {
        "home": (home_owner, home_owner_id, {"both", "home_only"}),
        "second": (second_owner, owner_id, {"both", "second_only"}),
    }
    for clinic, (headers, me, allowed) in may.items():
        patient = await _patient(client, headers)
        for name, user_id in person.items():
            for path, (body, field, message) in _bodies(patient, user_id).items():
                case = f"{clinic} {path} {name}"
                created = await client.post(f"{API}/{path}", json=body, headers=headers)
                mine = await client.post(f"{API}/{path}", json={**body, field: me}, headers=headers)
                assert mine.status_code == 201, mine.text
                edited = await client.patch(f"{API}/{path}/{mine.json()['id']}", json={field: user_id}, headers=headers)
                if name in allowed:
                    assert created.status_code == 201, f"{case}: {created.text}"
                    assert edited.status_code == 200, f"{case}: {edited.text}"
                    assert edited.json()[field] == user_id, case
                else:
                    assert created.status_code == 400 and message in _detail(created), f"{case}: {created.text}"
                    assert edited.status_code == 400 and message in _detail(edited), f"{case}: {edited.text}"


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["left", "inactive"])
async def test_records_of_a_colleague_who_left_stay_editable(client, db_session, how):
    clinic, owner, _ = await register(client)
    gone, _ = await make(client, owner, "therapist")
    patient = await _patient(client, owner)
    made = {}
    for path, (body, field, _) in _bodies(patient, gone).items():
        res = await client.post(f"{API}/{path}", json=body, headers=owner)
        assert res.status_code == 201, res.text
        made[path] = res.json()["id"]
    if how == "left":
        assert (await client.delete(f"{API}/users/{gone}", headers=owner)).status_code == 200
    else:
        await db_session.execute(update(User).where(User.id == uuid.UUID(gone)).values(is_active=False))
        await db_session.commit()

    # The forms send the unchanged person along with the change.
    changes = {
        "appointments": {"therapist_id": gone, "scheduled_at": "2027-01-05T06:00:00Z", "duration_minutes": 45},
        "treatments": {"therapist_id": gone, "notes": "Better"},
        "leads": {"assigned_to": gone, "stage": "contacted"},
    }
    for path, body in changes.items():
        res = await client.patch(f"{API}/{path}/{made[path]}", json=body, headers=owner)
        assert res.status_code == 200, f"{path}: {res.text}"
    # Nobody can be newly given to them.
    for path, (body, field, message) in _bodies(patient, gone).items():
        res = await client.post(f"{API}/{path}", json=body, headers=owner)
        assert res.status_code == 400 and message in _detail(res), res.text


@pytest.mark.asyncio
async def test_the_second_clinic_shows_the_shared_colleague_by_name(client, db_session):
    home, home_owner, _ = await register(client, "Home")
    second, second_owner, _ = await register(client, "Second")
    both, _ = await make(client, home_owner, "therapist")
    await db_session.execute(update(User).where(User.id == uuid.UUID(both)).values(first_name="Asha", last_name="Rao"))
    db_session.add(Membership(user_id=uuid.UUID(both), clinic_id=second, role="therapist"))
    await db_session.commit()
    patient = await _patient(client, second_owner)
    made = {}
    for path, (body, _, _) in _bodies(patient, both).items():
        res = await client.post(f"{API}/{path}", json=body, headers=second_owner)
        assert res.status_code == 201, res.text
        made[path] = res.json()

    async def get(path, **params):
        res = await client.get(f"{API}/{path}", params=params, headers=second_owner)
        assert res.status_code == 200, res.text
        body = res.json()
        return body if isinstance(body, list) else body.get("data", body.get("items"))

    assert [v["therapist_name"] for v in await get("appointments")] == ["Asha Rao"]
    assert [u["name"] for u in await get("users") if u["id"] == both] == ["Asha Rao"]
    assert [t["name"] for t in await get("appointments/therapists") if t["id"] == both] == ["Asha Rao"]
    for path, field in (("appointments", "therapist"), ("treatments", "therapist_id"), ("leads", "assigned_to")):
        assert [r["id"] for r in await get(path, **{field: both})] == [made[path]["id"]], path
        assert await get(path, **{field: str(uuid.uuid4())}) == [], path
    # The home clinic sees nothing of it.
    res = await client.get(f"{API}/appointments", params={"therapist": both}, headers=home_owner)
    assert res.json()["items" if "items" in res.json() else "data"] == []
