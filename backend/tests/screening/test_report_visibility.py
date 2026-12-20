"""Who sees a patient's Psychosocial report (9 Dec 2026).

The clinic owner holds "See screening answers" by default; another admin only
when the owner gives it (S-D-044, 19 Dec 2026). A therapist (scope "own")
sees the screeners they sent. Front desk sees none, whatever rows exist.
Goes through the same endpoints the Psychosocial patient page calls.
"""

from __future__ import annotations

import pytest

from tests.screening.conftest import API, make_patient, set_overrides
from tests.screening.test_api import answer_all, assign, consent, submit, token_of

pytestmark = pytest.mark.asyncio

PAGE_ROUTES = (
    "/patients/{pid}/psychosocial/sessions",
    "/patients/{pid}/psychosocial/summary",
    "/patients/{pid}/psychosocial/data",
    "/patients/{pid}/psychosocial/trend",
    "/psychosocial/sessions",
)


async def completed_screener(client, headers, patient_id) -> str:
    res = await assign(client, headers, patient_id, ["phq9"])
    assert res.status_code == 201, res.text
    token = token_of(res)
    await consent(client, token)
    await answer_all(client, token, "phq9", [1] * 9)
    done = await submit(client, token, "phq9")
    assert done.status_code == 200, done.text
    return res.json()["data"]["assignment"]["sessions"][0]["id"]


async def test_therapist_sees_the_report_of_a_screener_they_sent(
    client, db_session, env, therapist_auth_headers
):
    patient = await make_patient(db_session, env["clinic"].id)
    session_id = await completed_screener(client, therapist_auth_headers, patient.id)

    listed = await client.get(f"{API}/patients/{patient.id}/psychosocial/sessions", headers=therapist_auth_headers)
    assert listed.status_code == 200 and len(listed.json()["data"]) == 1
    detail = await client.get(f"{API}/psychosocial/sessions/{session_id}", headers=therapist_auth_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["session"]["status"] == "completed"
    worklist = await client.get(f"{API}/psychosocial/sessions?status=completed", headers=therapist_auth_headers)
    assert [r["session"]["id"] for r in worklist.json()["data"]] == [session_id]
    pdf = await client.get(f"{API}/patients/{patient.id}/psychosocial/report.pdf", headers=therapist_auth_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


async def test_owner_sees_every_report_by_default(client, db_session, env, auth_headers, therapist_auth_headers):
    """No row stored for the owner (the seeded admin, the clinic's only and
    oldest admin): the owner default shows the therapist's report."""
    patient = await make_patient(db_session, env["clinic"].id)
    session_id = await completed_screener(client, therapist_auth_headers, patient.id)
    for route in PAGE_ROUTES:
        res = await client.get(f"{API}{route.format(pid=patient.id)}", headers=auth_headers)
        assert res.status_code == 200, (route, res.text)
    detail = await client.get(f"{API}/psychosocial/sessions/{session_id}", headers=auth_headers)
    assert detail.status_code == 200 


async def test_other_admin_sees_a_report_only_when_the_owner_gives_it(
    client, db_session, env, auth_headers, therapist_auth_headers
):
    import uuid

    from app.core.security import create_access_token
    from app.models.membership import Membership
    from app.models.user import User
    from app.enums.user import UserRole

    patient = await make_patient(db_session, env["clinic"].id)
    session_id = await completed_screener(client, therapist_auth_headers, patient.id)
    other = User(id=uuid.uuid4(), clinic_id=env["clinic"].id, email=f"adm-{uuid.uuid4()}@avtest.com",
                 password_hash="x", role=UserRole.ADMIN, first_name="Other", last_name="Admin", is_active=True)
    db_session.add(other)
    await db_session.flush()
    db_session.add(Membership(user_id=other.id, clinic_id=env["clinic"].id, role=UserRole.ADMIN))
    await db_session.commit()
    headers = {"Authorization": "Bearer " + create_access_token(
        subject=str(other.id), clinic_id=str(env["clinic"].id), role="admin")}
    try:
        # /data only counts rows for erasure (screening.delete stays with every admin).
        for route in (r for r in PAGE_ROUTES if not r.endswith("/data")):
            res = await client.get(f"{API}{route.format(pid=patient.id)}", headers=headers)
            assert res.status_code == 403, (route, res.status_code)
        assert (await client.get(f"{API}/psychosocial/sessions/{session_id}", headers=headers)).status_code == 403
        give = await client.put(f"{API}/users/{other.id}/access", headers=auth_headers,
                                json={"access": {"screening_answers": True}})
        assert give.status_code == 200, give.text
        for route in PAGE_ROUTES:
            res = await client.get(f"{API}{route.format(pid=patient.id)}", headers=headers)
            assert res.status_code == 200, (route, res.text)
    finally:
        await client.delete(f"{API}/users/{other.id}", headers=auth_headers)


async def test_front_desk_never_sees_a_report(client, db_session, env, therapist_auth_headers, frontdesk_auth_headers):
    patient = await make_patient(db_session, env["clinic"].id)
    session_id = await completed_screener(client, therapist_auth_headers, patient.id)
    from tests.screening.conftest import user_by_email

    desk = await user_by_email(db_session, "frontdesk@avtest.com")
    try:
        await set_overrides(db_session, env["clinic"].id, desk.id, {"screening.assign": "all", "screening.view": "all"})
        for route in PAGE_ROUTES:
            res = await client.get(f"{API}{route.format(pid=patient.id)}", headers=frontdesk_auth_headers)
            assert res.status_code == 403, (route, res.status_code)
        detail = await client.get(f"{API}/psychosocial/sessions/{session_id}", headers=frontdesk_auth_headers)
        assert detail.status_code == 403
    finally:
        await set_overrides(db_session, env["clinic"].id, desk.id, {})
