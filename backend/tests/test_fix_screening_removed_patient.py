"""BT-A1, BT-D12: a removed patient's screening links and results are closed.

Every public link route answers like a stopped link, staff get the patient's
404, and after the patient is restored everything works as before.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from app.models.psychosocial import (
    PsychosocialAssignment,
    PsychosocialConsent,
    PsychosocialLinkRequest,
    PsychosocialSession,
    PsychosocialSharedReport,
)
from app.screening.consent import CONSENT_TEXT_VERSION
from tests.screening.conftest import API, _reset_limiters, env, make_patient  # noqa: F401 (fixtures)

pytestmark = pytest.mark.asyncio


async def send(client, headers, patient_id, instruments=("phq9",)) -> tuple[str, str]:
    res = await client.post(
        f"{API}/patients/{patient_id}/psychosocial/sessions",
        json={"instruments": list(instruments), "allow_recent": True},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    data = res.json()["data"]
    return data["assignment"]["id"], data["screener_path"].rsplit("/", 1)[1]


async def fill(client, token, upto=9, submit=True):
    res = await client.post(f"{API}/screener/{token}/consent", json={"text_version": CONSENT_TEXT_VERSION})
    assert res.status_code == 200, res.text
    for n in range(1, upto + 1):
        res = await client.post(
            f"{API}/screener/{token}/answers", json={"instrument_id": "phq9", "item_id": f"phq9_{n}", "value": 1}
        )
        assert res.status_code == 200, res.text
    if submit:
        res = await client.post(f"{API}/screener/{token}/submit", json={"instrument_id": "phq9"})
        assert res.status_code == 200, res.text


async def remove(db, patient, removed=True):
    patient.deleted_at = datetime.now(timezone.utc) if removed else None
    await db.commit()


def stopped(res) -> bool:
    detail = res.json().get("detail")
    return res.status_code == 410 and detail["code"] == "LINK_CANCELLED" and bool(detail["clinic_name"])


@pytest.fixture
async def shared(client, db_session, env, therapist_auth_headers):  # noqa: F811
    patient = await make_patient(db_session, env["clinic"].id)
    assignment_id, done = await send(client, therapist_auth_headers, patient.id)
    await fill(client, done)
    res = await client.post(
        f"{API}/psychosocial/assignments/{assignment_id}/share",
        json={"advice": "Private advice", "explained": True},
        headers=therapist_auth_headers,
    )
    assert res.status_code == 201, res.text
    report = res.json()["data"]["report_path"].rsplit("/", 1)[1]
    return patient, assignment_id, done, report


async def test_shared_report_stops_and_comes_back(client, db_session, shared):
    patient, _, _, report = shared
    await remove(db_session, patient)
    assert stopped(await client.get(f"{API}/screener/report/{report}"))
    opened = await client.post(f"{API}/screener/report/{report}/open", json={"birth_year": None})
    assert stopped(opened)
    assert "Private advice" not in opened.text and "score" not in opened.text
    count = select(PsychosocialSharedReport.open_count).where(PsychosocialSharedReport.patient_id == patient.id)
    assert await db_session.scalar(count) == 0

    await remove(db_session, patient, removed=False)
    opened = await client.post(f"{API}/screener/report/{report}/open", json={"birth_year": None})
    assert opened.status_code == 200 and opened.json()["data"]["advice"] == "Private advice"


async def test_wrong_year_tries_are_not_counted_while_removed(client, db_session, shared):
    patient, _, _, report = shared
    await db_session.execute(
        update(PsychosocialSharedReport)
        .where(PsychosocialSharedReport.patient_id == patient.id)
        .values(birth_year_check=True)
    )
    await remove(db_session, patient)
    for _ in range(6):
        assert stopped(await client.post(f"{API}/screener/report/{report}/open", json={"birth_year": 1950}))
    row = await db_session.scalar(
        select(PsychosocialSharedReport)
        .where(PsychosocialSharedReport.patient_id == patient.id)
        .execution_options(populate_existing=True)
    )
    assert row.failed_attempts == 0 and row.locked_at is None


async def test_open_screener_stops_on_every_route_and_comes_back(
    client, db_session, env, therapist_auth_headers  # noqa: F811
):
    patient = await make_patient(db_session, env["clinic"].id)
    _, token = await send(client, therapist_auth_headers, patient.id)
    await fill(client, token, upto=9, submit=False)
    await remove(db_session, patient)

    answer = {"instrument_id": "phq9", "item_id": "phq9_10", "value": 1}
    assert stopped(await client.get(f"{API}/screener/{token}"))
    assert stopped(await client.post(f"{API}/screener/{token}/consent", json={"text_version": CONSENT_TEXT_VERSION}))
    assert stopped(await client.post(f"{API}/screener/{token}/answers", json=answer))
    assert stopped(await client.post(f"{API}/screener/{token}/submit", json={"instrument_id": "phq9"}))
    assert stopped(await client.post(f"{API}/screener/{token}/withdraw"))
    assert stopped(await client.post(f"{API}/screener/{token}/request-link"))
    session = await db_session.scalar(
        select(PsychosocialSession)
        .where(PsychosocialSession.patient_id == patient.id)
        .execution_options(populate_existing=True)
    )
    assert session.status == "in_progress" and len(session.responses) == 9

    await remove(db_session, patient, removed=False)
    res = await client.post(f"{API}/screener/{token}/submit", json={"instrument_id": "phq9"})
    assert res.status_code == 200, res.text


async def test_expired_link_of_a_removed_patient_does_not_offer_a_new_one(
    client, db_session, env, therapist_auth_headers  # noqa: F811
):
    patient = await make_patient(db_session, env["clinic"].id)
    _, token = await send(client, therapist_auth_headers, patient.id)
    await db_session.execute(
        update(PsychosocialAssignment)
        .where(PsychosocialAssignment.patient_id == patient.id)
        .values(expires_at=datetime.now(timezone.utc) - timedelta(hours=1))
    )
    await remove(db_session, patient)
    assert stopped(await client.get(f"{API}/screener/{token}"))
    assert stopped(await client.post(f"{API}/screener/{token}/request-link"))
    asked = select(func.count()).select_from(PsychosocialLinkRequest).where(
        PsychosocialLinkRequest.patient_id == patient.id
    )
    assert await db_session.scalar(asked) == 0


async def test_submitted_screener_still_says_received(client, db_session, shared):
    """Nothing is shown or collected there, so the patient keeps the thank-you page (as for a paused clinic)."""
    patient, _, done, _ = shared
    await remove(db_session, patient)
    res = await client.get(f"{API}/screener/{done}")
    assert res.status_code == 409 and res.json()["detail"]["code"] == "ALREADY_COMPLETED"


async def test_consent_link_stops_and_comes_back(client, db_session, env, therapist_auth_headers):  # noqa: F811
    patient = await make_patient(db_session, env["clinic"].id)
    _, token = await send(client, therapist_auth_headers, patient.id)
    assert (await client.post(f"{API}/screener/{token}/withdraw")).status_code == 200
    res = await client.post(
        f"{API}/patients/{patient.id}/psychosocial/consent-request",
        json={"expires_in_days": 7},
        headers=therapist_auth_headers,
    )
    assert res.status_code == 201, res.text
    consent = res.json()["data"]["consent_path"].rsplit("/", 1)[1]
    yes = {"accept": True, "text_version": CONSENT_TEXT_VERSION}

    await remove(db_session, patient)
    assert stopped(await client.get(f"{API}/screener/reconsent/{consent}"))
    assert stopped(await client.post(f"{API}/screener/reconsent/{consent}/answer", json=yes))
    granted = select(func.count()).select_from(PsychosocialConsent).where(
        PsychosocialConsent.patient_id == patient.id, PsychosocialConsent.status == "granted"
    )
    assert await db_session.scalar(granted) == 0

    await remove(db_session, patient, removed=False)
    assert (await client.post(f"{API}/screener/reconsent/{consent}/answer", json=yes)).status_code == 200


async def test_staff_get_the_patients_404_by_result_id(
    client, db_session, shared, auth_headers, therapist_auth_headers
):
    patient, assignment_id, _, _ = shared
    session_id = await db_session.scalar(
        select(PsychosocialSession.id).where(PsychosocialSession.patient_id == patient.id)
    )
    url = f"{API}/psychosocial/sessions/{session_id}"
    assert (await client.get(url, headers=therapist_auth_headers)).status_code == 200
    await remove(db_session, patient)
    for headers in (auth_headers, therapist_auth_headers):
        res = await client.get(url, headers=headers)
        assert res.status_code == 404 and res.json()["detail"]["message"] == "Patient not found."
    res = await client.post(f"{url}/referral-actions", json={"action": "other"}, headers=therapist_auth_headers)
    assert res.status_code == 404
    await remove(db_session, patient, removed=False)
    assert (await client.get(url, headers=therapist_auth_headers)).status_code == 200


async def test_no_new_link_for_a_removed_patient(client, db_session, env, therapist_auth_headers):  # noqa: F811
    patient = await make_patient(db_session, env["clinic"].id)
    assignment_id, _ = await send(client, therapist_auth_headers, patient.id)
    await remove(db_session, patient)
    res = await client.post(
        f"{API}/psychosocial/assignments/{assignment_id}/link", json={}, headers=therapist_auth_headers
    )
    assert res.status_code == 404
    # Closing one is still possible: it only takes access away.
    res = await client.post(f"{API}/psychosocial/assignments/{assignment_id}/cancel", headers=therapist_auth_headers)
    assert res.status_code == 200
