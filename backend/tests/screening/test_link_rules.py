"""Link rules of 6 Dec 2026: 24 hour links, "ask for a new link", submitted
links, and a picked repeat date.

Every write is checked in the database, not only by status code.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.timezone import CLINIC_TZ, clinic_today
from app.models.audit import AuditLog
from app.models.product import WorkspaceProduct
from app.models.psychosocial import (
    PsychosocialAssignment,
    PsychosocialLinkRequest,
    PsychosocialSchedule,
)
from app.services.psychosocial import aware, utcnow
from app.services.psychosocial_schedule import add_months, interval_until, schedule_state
from tests.screening.conftest import API, entitle, make_patient, set_overrides, user_by_email
from tests.screening.test_api import answer, answer_all, assign, code_of, consent, submit, token_of

pytestmark = pytest.mark.asyncio

GONE = "This link is no longer active. You can ask the clinic for a new one."
RECEIVED = "Your answers have been received. Thank you."


async def sent(client, db, env, headers, instruments=("phq9",), **extra):
    patient = await make_patient(db, env["clinic"].id)
    res = await assign(client, headers, patient.id, list(instruments), **extra)
    assert res.status_code == 201, res.text
    return patient, token_of(res), uuid.UUID(res.json()["data"]["assignment"]["id"])


async def row_of(db, assignment_id) -> PsychosocialAssignment:
    row = await db.get(PsychosocialAssignment, assignment_id)
    await db.refresh(row)
    return row


async def expire(db, assignment_id):
    await db.execute(
        update(PsychosocialAssignment)
        .where(PsychosocialAssignment.id == assignment_id)
        .values(expires_at=utcnow() - timedelta(minutes=1))
    )
    await db.commit()


async def requests_of(db, assignment_id) -> list[PsychosocialLinkRequest]:
    rows = (
        await db.scalars(
            select(PsychosocialLinkRequest)
            .where(PsychosocialLinkRequest.assignment_id == assignment_id)
            .order_by(PsychosocialLinkRequest.requested_at)
            .execution_options(populate_existing=True)
        )
    ).all()
    return list(rows)


async def pending(client, headers):
    res = await client.get(f"{API}/psychosocial/link-requests", headers=headers)
    assert res.status_code == 200, res.text
    return res.json()["data"]


async def audit_actions(db, assignment_id):
    return (
        await db.scalars(select(AuditLog.action).where(AuditLog.entity_id == assignment_id))
    ).all()


def assert_24_hours(expires_at, before, after):
    value = aware(expires_at)
    assert before + timedelta(hours=24) <= value <= after + timedelta(hours=24), value


# --- 24 hours, set by the server ---------------------------------------------
@pytest.mark.parametrize("client_value", [None, 0, 3, 7, 30, 365, -1, "soon"])
async def test_link_lasts_24_hours_whatever_the_client_sends(
    client, db_session, env, therapist_auth_headers, client_value
):
    patient = await make_patient(db_session, env["clinic"].id)
    body = {"instruments": ["phq9"]}
    if client_value is not None:
        body["expires_in_days"] = client_value
    before = utcnow()
    res = await client.post(
        f"{API}/patients/{patient.id}/psychosocial/sessions", json=body, headers=therapist_auth_headers
    )
    assert res.status_code == 201, res.text
    a_id = uuid.UUID(res.json()["data"]["assignment"]["id"])
    assert_24_hours((await row_of(db_session, a_id)).expires_at, before, utcnow())


async def test_new_link_button_also_gives_24_hours(client, db_session, env, therapist_auth_headers):
    _, _, a_id = await sent(client, db_session, env, therapist_auth_headers)
    await expire(db_session, a_id)
    for body in ({}, {"expires_in_days": 30}):
        before = utcnow()
        res = await client.post(
            f"{API}/psychosocial/assignments/{a_id}/link", json=body, headers=therapist_auth_headers
        )
        assert res.status_code == 200, res.text
        assert_24_hours((await row_of(db_session, a_id)).expires_at, before, utcnow())


async def test_link_sent_earlier_keeps_its_own_end_time(client, db_session, env, therapist_auth_headers):
    _, token, a_id = await sent(client, db_session, env, therapist_auth_headers)
    old_end = utcnow() + timedelta(days=6)
    await db_session.execute(
        update(PsychosocialAssignment).where(PsychosocialAssignment.id == a_id).values(expires_at=old_end)
    )
    await db_session.commit()
    assert (await client.get(f"{API}/screener/{token}")).status_code == 200
    assert aware((await row_of(db_session, a_id)).expires_at) == old_end


# --- ask for a new link -------------------------------------------------------
async def test_request_approve_flow(client, db_session, env, therapist_auth_headers, auth_headers):
    patient, token, a_id = await sent(client, db_session, env, therapist_auth_headers, ("phq9",))
    await consent(client, token)
    await answer(client, token, "phq9", "phq9_1", 1)

    early = await client.post(f"{API}/screener/{token}/request-link")
    assert early.status_code == 409 and code_of(early) == "LINK_STILL_ACTIVE"

    await expire(db_session, a_id)
    page = await client.get(f"{API}/screener/{token}")
    assert page.status_code == 410 and code_of(page) == "LINK_EXPIRED"
    assert page.json()["detail"]["message"] == GONE
    assert page.json()["detail"]["new_link_requested"] is False

    for _ in range(3):  # one pending request however often the button is tapped
        res = await client.post(f"{API}/screener/{token}/request-link")
        assert res.status_code == 200, res.text
        assert res.json()["data"] == {"requested": True}
    rows = await requests_of(db_session, a_id)
    assert [r.status for r in rows] == ["pending"]
    assert (await audit_actions(db_session, a_id)).count("psychosocial.new_link_requested") == 1
    assert (await client.get(f"{API}/screener/{token}")).json()["detail"]["new_link_requested"] is True

    # Staff who send links see it; no results in the list.
    listed = await pending(client, auth_headers)
    mine = [r for r in listed if r["assignment_id"] == str(a_id)]
    assert len(mine) == 1
    assert set(mine[0]) == {
        "id", "assignment_id", "patient_id", "patient_name", "screeners", "sent_at", "requested_at",
    }

    before = utcnow()
    ok = await client.post(f"{API}/psychosocial/link-requests/{mine[0]['id']}/approve", headers=auth_headers)
    assert ok.status_code == 200, ok.text
    data = ok.json()["data"]
    assert data["status"] == "approved" and data["patient_first_name"] == patient.first_name
    row = await row_of(db_session, a_id)
    assert_24_hours(row.expires_at, before, utcnow())
    request = (await requests_of(db_session, a_id))[0]
    assert request.status == "approved" and request.decided_by == env["admin"].id and request.decided_at
    assert "psychosocial.new_link_approved" in await audit_actions(db_session, a_id)

    # Same link, same assignment, the saved answer is still there.
    opened = await client.get(f"{API}/screener/{token}")
    assert opened.status_code == 200, opened.text
    assert opened.json()["data"]["questionnaires"][0]["answers"] == {"phq9_1": 1}
    assert [r for r in await pending(client, auth_headers) if r["assignment_id"] == str(a_id)] == []

    again = await client.post(f"{API}/psychosocial/link-requests/{mine[0]['id']}/approve", headers=auth_headers)
    assert again.status_code == 409 and code_of(again) == "REQUEST_ANSWERED"

    # It can stop again, and the patient can ask again.
    await expire(db_session, a_id)
    assert (await client.post(f"{API}/screener/{token}/request-link")).status_code == 200
    assert [r.status for r in await requests_of(db_session, a_id)] == ["approved", "pending"]


async def test_decline_leaves_the_link_closed_and_allows_asking_again(
    client, db_session, env, therapist_auth_headers
):
    _, token, a_id = await sent(client, db_session, env, therapist_auth_headers)
    await expire(db_session, a_id)
    end = aware((await row_of(db_session, a_id)).expires_at)
    await client.post(f"{API}/screener/{token}/request-link")
    request_id = (await requests_of(db_session, a_id))[0].id
    res = await client.post(
        f"{API}/psychosocial/link-requests/{request_id}/decline", headers=therapist_auth_headers
    )
    assert res.status_code == 200, res.text
    assert res.json()["data"]["status"] == "declined"
    assert res.json()["data"]["patient_phone"] is None and res.json()["data"]["expires_at"] is None
    assert aware((await row_of(db_session, a_id)).expires_at) == end
    assert "psychosocial.new_link_declined" in await audit_actions(db_session, a_id)
    page = await client.get(f"{API}/screener/{token}")
    assert page.status_code == 410 and page.json()["detail"]["new_link_requested"] is False
    assert (await client.post(f"{API}/screener/{token}/request-link")).status_code == 200


async def test_database_allows_one_pending_request_per_link(client, db_session, env, therapist_auth_headers):
    _, token, a_id = await sent(client, db_session, env, therapist_auth_headers)
    await expire(db_session, a_id)
    await client.post(f"{API}/screener/{token}/request-link")
    first = (await requests_of(db_session, a_id))[0]
    db_session.add(
        PsychosocialLinkRequest(
            id=uuid.uuid4(), clinic_id=first.clinic_id, patient_id=first.patient_id,
            assignment_id=a_id, status="pending", requested_at=utcnow(),
        )
    )
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.parametrize("action", ["new_link", "cancel", "withdraw"])
async def test_request_closes_when_it_no_longer_applies(
    client, db_session, env, therapist_auth_headers, action
):
    patient, token, a_id = await sent(client, db_session, env, therapist_auth_headers)
    await expire(db_session, a_id)
    await client.post(f"{API}/screener/{token}/request-link")
    request_id = (await requests_of(db_session, a_id))[0].id
    if action == "new_link":
        res = await client.post(
            f"{API}/psychosocial/assignments/{a_id}/link", json={}, headers=therapist_auth_headers
        )
    elif action == "cancel":
        res = await client.post(
            f"{API}/psychosocial/assignments/{a_id}/cancel", headers=therapist_auth_headers
        )
    else:
        other = await assign(client, therapist_auth_headers, patient.id, ["gad7"])
        res = await client.post(f"{API}/screener/{token_of(other)}/withdraw")
    assert res.status_code == 200, res.text
    assert [r.status for r in await requests_of(db_session, a_id)] == ["closed"]
    late = await client.post(
        f"{API}/psychosocial/link-requests/{request_id}/approve", headers=therapist_auth_headers
    )
    assert late.status_code == 409 and code_of(late) == "REQUEST_ANSWERED"
    if action != "new_link":
        asked = await client.post(f"{API}/screener/{token}/request-link")
        assert asked.status_code == 410 and code_of(asked) == "LINK_CANCELLED"


async def test_staff_access_and_other_clinic(
    client, db_session, env, therapist_auth_headers, auth_headers
):
    _, token, a_id = await sent(client, db_session, env, therapist_auth_headers)
    await expire(db_session, a_id)
    await client.post(f"{API}/screener/{token}/request-link")
    request_id = (await requests_of(db_session, a_id))[0].id

    # Another clinic with the product: sees nothing, cannot decide.
    email = f"other_{uuid.uuid4().hex[:8]}@test.com"
    reg = await client.post(
        f"{API}/auth/register",
        json={"clinic_name": "Other", "email": email, "password": "password123",
              "first_name": "A", "last_name": "B"},
    )
    other = {"Authorization": f"Bearer {reg.json()['data']['access_token']}"}
    await entitle(db_session, (await user_by_email(db_session, email)).clinic_id)
    assert await pending(client, other) == []
    for verb in ("approve", "decline"):
        res = await client.post(f"{API}/psychosocial/link-requests/{request_id}/{verb}", headers=other)
        assert res.status_code == 404 and code_of(res) == "REQUEST_NOT_FOUND", res.text

    # A user without screening.assign.
    await set_overrides(db_session, env["clinic"].id, env["therapist"].id, {"screening.view": "own"})
    assert (await client.get(f"{API}/psychosocial/link-requests", headers=therapist_auth_headers)).status_code == 403
    for verb in ("approve", "decline"):
        res = await client.post(
            f"{API}/psychosocial/link-requests/{request_id}/{verb}", headers=therapist_auth_headers
        )
        assert res.status_code == 403
    assert (await client.get(f"{API}/psychosocial/link-requests")).status_code == 401
    assert [r.status for r in await requests_of(db_session, a_id)] == ["pending"]


async def test_front_desk_never_decides(
    client, db_session, env, therapist_auth_headers, frontdesk_auth_headers, auth_headers
):
    """Front desk may send links (tool switch) but never sees or decides requests."""
    _, token, a_id = await sent(client, db_session, env, therapist_auth_headers)
    await expire(db_session, a_id)
    await client.post(f"{API}/screener/{token}/request-link")
    request_id = (await requests_of(db_session, a_id))[0].id
    desk = await user_by_email(db_session, "frontdesk@avtest.com")
    await set_overrides(db_session, env["clinic"].id, desk.id, {})
    tools = f"{API}/users/{desk.id}/tools"
    try:
        # Without the Psychosocial switch the capability check stops the desk.
        for verb in ("approve", "decline"):
            res = await client.post(
                f"{API}/psychosocial/link-requests/{request_id}/{verb}", headers=frontdesk_auth_headers
            )
            assert res.status_code == 403, res.text
        # With the switch (they can send links) the role check still stops them.
        on = await client.put(tools, json={"tools": ["psycho-social-screening"]}, headers=auth_headers)
        assert on.status_code == 200, on.text
        assert await pending(client, frontdesk_auth_headers) == []
        for verb in ("approve", "decline"):
            res = await client.post(
                f"{API}/psychosocial/link-requests/{request_id}/{verb}", headers=frontdesk_auth_headers
            )
            assert res.status_code == 403 and code_of(res) == "REQUEST_NOT_ALLOWED", res.text
        assert [r.status for r in await requests_of(db_session, a_id)] == ["pending"]
    finally:
        await client.put(tools, json={"tools": []}, headers=auth_headers)
        await set_overrides(db_session, env["clinic"].id, desk.id, {})
    # The admin can.
    assert len(await pending(client, auth_headers)) == 1


async def test_unavailable_clinic_takes_no_requests(client, db_session, env, therapist_auth_headers):
    _, token, a_id = await sent(client, db_session, env, therapist_auth_headers)
    await expire(db_session, a_id)
    where = (
        WorkspaceProduct.clinic_id == env["clinic"].id,
        WorkspaceProduct.product_id == "psycho-social-screening",
    )
    await db_session.execute(update(WorkspaceProduct).where(*where).values(valid_until=utcnow() - timedelta(days=1)))
    await db_session.commit()
    try:
        res = await client.post(f"{API}/screener/{token}/request-link")
        assert res.status_code == 403 and code_of(res) == "SCREENING_UNAVAILABLE"
        assert await requests_of(db_session, a_id) == []
    finally:
        await db_session.execute(update(WorkspaceProduct).where(*where).values(valid_until=None))
        await db_session.commit()


# --- submitted links -----------------------------------------------------------
async def test_submitted_link_only_ever_says_received(client, db_session, env, therapist_auth_headers):
    _, token, a_id = await sent(client, db_session, env, therapist_auth_headers, ("gad7",))
    await consent(client, token)
    await answer_all(client, token, "gad7", [3] * 7)
    assert (await submit(client, token, "gad7")).status_code == 200

    async def check():
        page = await client.get(f"{API}/screener/{token}")
        assert page.status_code == 409 and code_of(page) == "ALREADY_COMPLETED"
        detail = page.json()["detail"]
        assert detail["message"] == RECEIVED
        assert set(detail) == {"code", "message", "clinic_name"}  # no answers, no scores
        asked = await client.post(f"{API}/screener/{token}/request-link")
        assert asked.status_code == 409 and code_of(asked) == "ALREADY_COMPLETED"

    await check()
    await expire(db_session, a_id)
    await check()
    where = (
        WorkspaceProduct.clinic_id == env["clinic"].id,
        WorkspaceProduct.product_id == "psycho-social-screening",
    )
    await db_session.execute(update(WorkspaceProduct).where(*where).values(valid_until=utcnow() - timedelta(days=1)))
    await db_session.commit()
    try:
        await check()
    finally:
        await db_session.execute(update(WorkspaceProduct).where(*where).values(valid_until=None))
        await db_session.commit()
    assert await requests_of(db_session, a_id) == []


async def test_deleting_screening_data_removes_requests(
    client, db_session, env, therapist_auth_headers, auth_headers
):
    patient, token, a_id = await sent(client, db_session, env, therapist_auth_headers)
    await expire(db_session, a_id)
    await client.post(f"{API}/screener/{token}/request-link")
    await set_overrides(db_session, env["clinic"].id, env["admin"].id, {"screening.delete": "all"})
    res = await client.post(
        f"{API}/patients/{patient.id}/psychosocial/data/delete",
        json={"confirm": "DELETE"}, headers=auth_headers,
    )
    assert res.status_code == 200, res.text
    assert await requests_of(db_session, a_id) == []


# --- repeat on a picked date ---------------------------------------------------
def test_add_months_keeps_the_day_or_takes_month_end():
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert add_months(date(2026, 12, 6), 12) == date(2027, 12, 6)
    assert add_months(date(2026, 11, 15), 2) == date(2027, 1, 15)


def test_interval_until_bounds():
    today = date(2027, 1, 10)
    assert interval_until(date(2027, 1, 11), today) == 7  # shortest a repeat can be
    assert interval_until(date(2027, 2, 7), today) == 28
    assert interval_until(date(2028, 1, 10), today) == 364  # 12 months, kept to 52 weeks
    for bad in (today, date(2027, 1, 9), date(2028, 1, 11)):
        with pytest.raises(Exception) as caught:
            interval_until(bad, today)
        assert caught.value.detail["code"] == "INVALID_REPEAT_DATE"


def test_picked_date_decides_until_answered_on_or_after_it():
    picked = date(2027, 7, 6)
    midnight = datetime.combine(picked, time.min, CLINIC_TZ)
    base = dict(
        started_at=datetime(2027, 1, 6, tzinfo=timezone.utc), interval_days=181,
        open_link=False, consent_withdrawn=False, first_due_on=picked,
    )
    jan = datetime(2027, 1, 7, tzinfo=timezone.utc)
    assert schedule_state(last_completed_at=None, now=jan, **base) == ("upcoming", midnight)
    assert schedule_state(last_completed_at=jan, now=jan, **base) == ("upcoming", midnight)
    assert schedule_state(last_completed_at=jan, now=midnight, **base) == ("due", midnight)
    done = midnight + timedelta(days=2)
    assert schedule_state(last_completed_at=done, now=done, **base) == ("upcoming", done + timedelta(days=181))


async def test_send_with_a_picked_date(client, db_session, env, therapist_auth_headers):
    patient = await make_patient(db_session, env["clinic"].id)
    today = clinic_today()

    async def send(**body):
        return await client.post(
            f"{API}/patients/{patient.id}/psychosocial/sessions",
            json={"instruments": ["phq9"], "allow_recent": True, **body},
            headers=therapist_auth_headers,
        )

    for bad in (today, today - timedelta(days=1), add_months(today, 12) + timedelta(days=1)):
        res = await send(repeat_on=bad.isoformat())
        assert res.status_code == 422 and code_of(res) == "INVALID_REPEAT_DATE", (bad, res.text)
    for bad_body in ({"repeat_on": "July"}, {"repeat_on": ""}, {"repeat_on": "2027-02-30"},
                     {"repeat_on": add_months(today, 6).isoformat(), "repeat_every_weeks": 2}):
        assert (await send(**bad_body)).status_code == 422, bad_body
    assert (await db_session.scalars(
        select(PsychosocialAssignment).where(PsychosocialAssignment.patient_id == patient.id)
    )).all() == []

    picked = add_months(today, 6)
    assert (await send(repeat_on=picked.isoformat())).status_code == 201
    schedule = await db_session.scalar(
        select(PsychosocialSchedule).where(PsychosocialSchedule.patient_id == patient.id)
    )
    assert schedule.first_due_on == picked and schedule.interval_days == (picked - today).days
    assert (await send(repeat_on=add_months(today, 12).isoformat())).status_code == 201

    # An interval replaces the picked date.
    assert (await send(repeat_every_weeks=2)).status_code == 201
    await db_session.refresh(schedule)
    assert schedule.first_due_on is None and schedule.interval_days == 14


async def test_due_list_follows_the_picked_date(client, db_session, env, therapist_auth_headers):
    patient = await make_patient(db_session, env["clinic"].id)
    picked = add_months(clinic_today(), 6)
    res = await assign(client, therapist_auth_headers, patient.id, ["phq9"], repeat_on=picked.isoformat())
    token = token_of(res)
    await consent(client, token)
    await answer_all(client, token, "phq9", [0] * 9)
    await submit(client, token, "phq9")
    rows = (await client.get(
        f"{API}/patients/{patient.id}/psychosocial/schedules", headers=therapist_auth_headers
    )).json()["data"]
    assert rows[0]["state"] == "upcoming"
    assert aware(datetime.fromisoformat(rows[0]["next_due_at"])).astimezone(CLINIC_TZ).date() == picked
