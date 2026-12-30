"""Lane 3-PATIENTS: reading never checks stored patients, input is checked in plain words,
search text is taken literally, and a save on top of somebody else's save is refused."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from app.core.config import settings
from app.models.patient import Patient
from app.models.user import User
from app.schemas.patient import PatientRead
from app.schemas.patient_fields import PatientFields

pytestmark = pytest.mark.asyncio
URL = f"{settings.API_V1_PREFIX}/patients"


async def register(client, name="Other"):
    email = f"{name.lower()}-{uuid.uuid4().hex[:8]}@test.com"
    res = await client.post(
        f"{settings.API_V1_PREFIX}/auth/register",
        json={"clinic_name": f"{name} clinic", "email": email, "password": "password123", "first_name": name, "last_name": "Admin"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['data']['access_token']}"}, email


async def add(client, headers, **extra):
    body = {"first_name": "Asha", "last_name": "Rao", "age": 40, "phone": "9812300001", "chief_complaint": "Knee pain", **extra}
    return await client.post(URL, json=body, headers=headers)


async def made(client, headers, **extra):
    res = await add(client, headers, **extra)
    assert res.status_code == 201, res.text
    return res.json()["data"]


def said(res):
    detail = res.json()["detail"]
    return detail if isinstance(detail, str) else " ".join(d["msg"] for d in detail)


# ------------------------------------------------------------ BT-C2.read


@pytest.mark.parametrize("first, last", [("Amit", "(knee pain)"), ("आशा", "शर्मा"), ("Asha/Ravi", ""), ("", ""), ("A" * 100, "B" * 100)])
async def test_a_stored_name_that_breaks_the_rule_is_readable(client, db_session, first, last):
    headers, _ = await register(client, "Names")
    good = await made(client, headers)
    odd = await made(client, headers)
    await db_session.execute(
        text("update patients set first_name=:f, last_name=:l where id=:i"), {"f": first, "l": last, "i": odd["id"]}
    )
    await db_session.commit()
    listed = await client.get(URL, headers=headers)
    assert listed.status_code == 200, listed.text
    assert {p["id"] for p in listed.json()["data"]} == {good["id"], odd["id"]}
    one = await client.get(f"{URL}/{odd['id']}", headers=headers)
    assert one.status_code == 200
    assert (one.json()["data"]["first_name"], one.json()["data"]["last_name"]) == (first, last)
    # another field can be changed without touching the name
    res = await client.patch(f"{URL}/{odd['id']}", json={"phone": "9812300009"}, headers=headers)
    assert res.status_code == 200, res.text
    # the input rule stays
    assert (await client.patch(f"{URL}/{odd['id']}", json={"first_name": "आशा"}, headers=headers)).status_code == 422
    assert (await add(client, headers, first_name="Amit (knee)")).status_code == 422


@pytest.mark.parametrize("dob", [date(1800, 1, 1), date(2199, 1, 1)])
async def test_a_stored_date_of_birth_that_breaks_the_rule_is_readable(client, db_session, dob):
    headers, _ = await register(client, "Dob")
    p = await made(client, headers)
    await db_session.execute(text("update patients set date_of_birth=:d where id=:i"), {"d": dob, "i": p["id"]})
    await db_session.commit()
    res = await client.get(URL, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["data"][0]["date_of_birth"] == dob.isoformat()


async def test_what_is_read_has_every_field_that_is_asked():
    assert set(PatientFields.model_fields) <= set(PatientRead.model_fields)
    assert not issubclass(PatientRead, PatientFields)
    assert set(PatientRead.model_fields) == {
        "id", "clinic_id", "display_number", "user_id", "first_name", "last_name", "date_of_birth", "phone", "gender",
        "chief_complaint", "referral_source", "age", "status", "preferred_language", "created_at", "updated_at",
    }


# ------------------------------------------------------------ BT-D1


async def test_a_patient_is_linked_only_to_a_user_of_this_clinic(client, db_session):
    headers, email = await register(client, "Mine")
    _, foreign_email = await register(client, "Theirs")
    mine = str(await db_session.scalar(select(User.id).where(User.email == email)))
    foreign = str(await db_session.scalar(select(User.id).where(User.email == foreign_email)))
    unknown = str(uuid.uuid4())

    answers = [await add(client, headers, user_id=u) for u in (foreign, unknown)]
    assert [a.status_code for a in answers] == [422, 422]
    assert answers[0].json() == answers[1].json()  # an id cannot be probed
    assert said(answers[0]) == "This user does not belong to your clinic."

    p = await made(client, headers, user_id=mine)
    assert p["user_id"] == mine
    for u in (foreign, unknown):
        assert (await client.patch(f"{URL}/{p['id']}", json={"user_id": u}, headers=headers)).status_code == 422
    assert (await client.patch(f"{URL}/{p['id']}", json={"user_id": None}, headers=headers)).json()["data"]["user_id"] is None
    assert (await client.get(URL, headers=headers)).json()["meta"]["total"] == 1

    # An old link to another clinic does not block other edits, even when it is sent back unchanged.
    await db_session.execute(text("update patients set user_id=:u where id=:i"), {"u": foreign, "i": p["id"]})
    await db_session.commit()
    res = await client.patch(f"{URL}/{p['id']}", json={"user_id": foreign, "age": 41}, headers=headers)
    assert res.status_code == 200, res.text


# ------------------------------------------------------------ LIVE-D7, BT-D7.patients


async def test_only_spaces_is_not_a_complaint(client):
    headers, _ = await register(client, "Spaces")
    res = await add(client, headers, chief_complaint="   \n")
    assert res.status_code == 422 and "Chief complaint is required" in said(res)
    p = await made(client, headers, chief_complaint="  Knee pain ")
    assert p["chief_complaint"] == "Knee pain"
    assert (await client.patch(f"{URL}/{p['id']}", json={"chief_complaint": "  "}, headers=headers)).status_code == 422
    # The Exercise Library sends none; that and an old page's "" keep working.
    body = {"first_name": "No", "last_name": "Complaint", "age": 30}
    assert (await client.post(URL, json=body, headers=headers)).status_code == 201
    assert (await client.post(URL, json={**body, "chief_complaint": ""}, headers=headers)).status_code == 201
    old = await client.post(URL, json={**body, "chief_complaint": None}, headers=headers)
    assert old.status_code == 201
    res = await client.patch(f"{URL}/{old.json()['data']['id']}", json={"age": 31}, headers=headers)
    assert res.status_code == 200


async def test_referral_source_fits_the_column(client):
    headers, _ = await register(client, "Referral")
    res = await add(client, headers, referral_source="L" * 256)
    assert res.status_code == 422 and "at most 255 characters" in said(res)
    p = await made(client, headers, referral_source="L" * 255 + "  ")
    assert p["referral_source"] == "L" * 255
    assert (await client.patch(f"{URL}/{p['id']}", json={"referral_source": "L" * 256}, headers=headers)).status_code == 422
    res = await client.patch(f"{URL}/{p['id']}", json={"referral_source": "  "}, headers=headers)
    assert res.status_code == 200 and res.json()["data"]["referral_source"] is None


# ------------------------------------------------------------ BT-D8.patients


async def test_percent_and_underscore_are_ordinary_letters(client, db_session):
    headers, _ = await register(client, "Search")
    await made(client, headers)
    odd = await made(client, headers, first_name="Ravi", phone="+44 20 7183 8750")

    async def found(term):
        res = await client.get(URL, params={"search": term}, headers=headers)
        assert res.status_code == 200, res.text
        return [p["first_name"] for p in res.json()["data"]]

    for term in ("%", "_", "%%", "As_a", "A%a", "\\", "/"):
        assert await found(term) == [], term
    assert await found("ASHA r") == ["Asha"]
    assert await found("98123 00001") == ["Asha"]
    assert await found("+91 98123-00001") == ["Asha"]
    assert await found("71838750") == ["Ravi"]
    await db_session.execute(text("update patients set last_name='50%_/off' where id=:i"), {"i": odd["id"]})
    await db_session.commit()
    for term in ("%", "_", "50%", "%_/"):
        assert await found(term) == ["Ravi"], term


# ------------------------------------------------------------ BT-B7.patient


async def test_a_save_on_an_old_page_is_refused_and_nothing_is_saved(client, db_session):
    headers, _ = await register(client, "Tabs")
    p = await made(client, headers)
    one = await client.patch(
        f"{URL}/{p['id']}", json={"phone": "9822222222", "expected_updated_at": p["updated_at"]}, headers=headers
    )
    assert one.status_code == 200, one.text
    two = await client.patch(
        f"{URL}/{p['id']}", json={"chief_complaint": "New", "expected_updated_at": p["updated_at"]}, headers=headers
    )
    assert two.status_code == 409
    assert two.json()["detail"] == {
        "code": "CHANGED_ELSEWHERE",
        "message": "Someone else changed this in the meantime. Reload to see the new version.",
    }
    now = (await client.get(f"{URL}/{p['id']}", headers=headers)).json()["data"]
    assert (now["phone"], now["chief_complaint"]) == ("+919822222222", "Knee pain")
    # The value of the own save goes on working, also written in another zone or without one.
    moment = datetime.fromisoformat(one.json()["data"]["updated_at"].replace("Z", "+00:00"))
    ist = moment.astimezone(timezone(timedelta(hours=5, minutes=30))).isoformat()
    three = await client.patch(f"{URL}/{p['id']}", json={"age": 41, "expected_updated_at": ist}, headers=headers)
    assert three.status_code == 200, three.text
    # An old page sends nothing and saves as before.
    assert (await client.patch(f"{URL}/{p['id']}", json={"age": 42}, headers=headers)).status_code == 200
    # Nothing to change: no conflict, no audit noise about the new field.
    res = await client.patch(f"{URL}/{p['id']}", json={"expected_updated_at": p["updated_at"]}, headers=headers)
    assert res.status_code == 200
    details = (await db_session.scalars(text("select details::text from audit_logs where entity_id=:i"), {"i": p["id"]})).all()
    assert details and not any("expected_updated_at" in (d or "") for d in details)


async def test_the_expected_time_does_not_open_another_clinic(client):
    headers, _ = await register(client, "Own")
    foreign, _ = await register(client, "Foreign")
    p = await made(client, headers)
    res = await client.patch(
        f"{URL}/{p['id']}", json={"age": 5, "expected_updated_at": p["updated_at"]}, headers=foreign
    )
    assert res.status_code == 404
