"""Who sees a patient's screenings (decision 10 Dec 2026, L-PSY-SCOPE).

Whoever holds "See screening answers" (screening.view / screening.refer) sees
ALL screenings of the clinic's patients, results, trend, report PDF and shared
reports, whoever sent the link. A therapist with the tool on holds it by
default, from the tool switch and from the staff access screen alike. Among
admins only the clinic owner holds it by default (S-D-044, 19 Dec 2026).
Front desk never sees anything. Another clinic sees nothing.
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pypdf import PdfReader

from app.core.access_areas import ROLE_SCOPES, SCREENING_ITEM
from app.core.access_service import rows_for_changes
from app.core.tool_capabilities import SCREENING_ON_ROWS, rows_when_on
from app.enums.user import UserRole
from tests.screening.conftest import API, make_patient, set_overrides, user_by_email
from tests.screening.test_trend_report import insert_completed

TOOL = "psycho-social-screening"
WHEN = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)

PAGE_ROUTES = (
    "/patients/{pid}/psychosocial/sessions",
    "/patients/{pid}/psychosocial/summary",
    "/patients/{pid}/psychosocial/trend",
    "/patients/{pid}/psychosocial/shares",
    "/psychosocial/sessions",
)


# ---------------------------------------------------------------------------
# the defaults themselves
# ---------------------------------------------------------------------------
def test_tool_switch_gives_a_therapist_results_for_all():
    assert SCREENING_ON_ROWS["screening.view"] == "all"
    assert SCREENING_ON_ROWS["screening.refer"] == "all"
    assert dict(rows_when_on(TOOL, "therapist"))["screening.view"] == "all"
    assert dict(rows_when_on(TOOL, "therapist"))["screening.refer"] == "all"


def test_access_screen_gives_a_therapist_results_for_all():
    rows = rows_for_changes(UserRole.THERAPIST, {}, {SCREENING_ITEM: True})
    assert {k: v.value for k, v in rows.items()} == {"screening.view": "all", "screening.refer": "all"}
    assert ROLE_SCOPES.get((SCREENING_ITEM, "therapist"), "all") == "all"


def test_tool_switch_gives_an_admin_no_results_rows():
    """S-D-044: switching the tool on for an admin writes no answer rows; only the
    clinic owner gets them back (core/tool_access.apply_tools)."""
    rows = dict(rows_when_on(TOOL, "admin"))
    assert "screening.view" not in rows and "screening.refer" not in rows
    assert rows["screening.configure"] == rows["screening.aggregates"] == rows["screening.delete"] == "all"


def test_front_desk_default_has_no_results_rows():
    rows = dict(rows_when_on(TOOL, "front_desk"))
    assert "screening.view" not in rows and "screening.refer" not in rows


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def default_rows(source: str) -> dict[str, str]:
    """The rows a therapist really gets by default, from the real code path."""

    if source == "tool_switch":
        return {k: str(v) for k, v in rows_when_on(TOOL, "therapist").items()}
    changes = rows_for_changes(UserRole.THERAPIST, {}, {SCREENING_ITEM: True})
    return {"screening.assign": "all", **{k: v.value for k, v in changes.items()}}


async def two_screenings_sent_by_others(db, env):
    """A patient with one screening sent by the admin and one by front desk."""

    desk = await user_by_email(db, "frontdesk@avtest.com")
    patient = await make_patient(db, env["clinic"].id)
    by_admin = await insert_completed(db, env["clinic"].id, patient.id, env["admin"].id, "phq9", 13, WHEN)
    by_desk = await insert_completed(db, env["clinic"].id, patient.id, desk.id, "gad7", 12, WHEN + timedelta(days=1))
    return patient, by_admin, by_desk


def listed_session_ids(res) -> set[str]:
    """Session ids in the patient page list (assignments, each with its sessions)."""

    return {s["id"] for a in res.json()["data"] for s in a["sessions"]}


def pdf_text(content: bytes) -> str:
    return " ".join(page.extract_text() for page in PdfReader(io.BytesIO(content)).pages)


# ---------------------------------------------------------------------------
# a default therapist sees what others sent
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("source", ["tool_switch", "access_screen"])
async def test_default_therapist_sees_screenings_sent_by_others(
    client, db_session, env, therapist_auth_headers, source
):
    await set_overrides(db_session, env["clinic"].id, env["therapist"].id, default_rows(source))
    patient, by_admin, by_desk = await two_screenings_sent_by_others(db_session, env)

    # list, patient page history, trend
    listed = await client.get(f"{API}/patients/{patient.id}/psychosocial/sessions", headers=therapist_auth_headers)
    assert listed.status_code == 200, listed.text
    assert listed_session_ids(listed) == {str(by_admin), str(by_desk)}
    for route in PAGE_ROUTES:
        res = await client.get(f"{API}{route.format(pid=patient.id)}", headers=therapist_auth_headers)
        assert res.status_code == 200, (route, res.text)
    worklist = await client.get(f"{API}/psychosocial/sessions?status=completed", headers=therapist_auth_headers)
    assert {r["session"]["id"] for r in worklist.json()["data"]} >= {str(by_admin), str(by_desk)}
    trend = await client.get(f"{API}/patients/{patient.id}/psychosocial/trend", headers=therapist_auth_headers)
    assert sorted(s["instrument_id"] for s in trend.json()["data"]["series"]) == ["gad7", "phq9"]

    # session detail, each one
    for sid in (by_admin, by_desk):
        detail = await client.get(f"{API}/psychosocial/sessions/{sid}", headers=therapist_auth_headers)
        assert detail.status_code == 200, detail.text

    # report PDF holds both screenings and no "only the ones you sent" note
    pdf = await client.get(f"{API}/patients/{patient.id}/psychosocial/report.pdf", headers=therapist_auth_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    text = pdf_text(pdf.content)
    assert "PHQ-9" in text and "GAD-7" in text
    assert "includes only the screenings sent by" not in " ".join(text.split())


async def test_default_therapist_can_share_and_revoke_what_others_sent(
    client, db_session, env, therapist_auth_headers, auth_headers
):
    from tests.screening.test_share import completed, share

    await set_overrides(db_session, env["clinic"].id, env["therapist"].id, default_rows("tool_switch"))
    patient, aid = await completed(client, db_session, env, auth_headers)  # sent and shared by the admin
    admin_share = await share(client, auth_headers, aid)
    assert admin_share.status_code == 201, admin_share.text
    admin_share_id = admin_share.json()["data"]["share"]["id"]

    # the therapist did not send it, and can still share it and see the shared reports
    mine = await share(client, therapist_auth_headers, aid)
    assert mine.status_code == 201, mine.text
    shares = await client.get(f"{API}/patients/{patient.id}/psychosocial/shares", headers=therapist_auth_headers)
    assert shares.status_code == 200
    assert {s["id"] for s in shares.json()["data"]} == {admin_share_id, mine.json()["data"]["share"]["id"]}
    revoked = await client.post(f"{API}/psychosocial/shares/{admin_share_id}/revoke", headers=therapist_auth_headers)
    assert revoked.status_code == 200, revoked.text


# ---------------------------------------------------------------------------
# who still sees nothing
# ---------------------------------------------------------------------------
async def test_front_desk_sees_nothing_even_with_the_tool_on(
    client, db_session, env, therapist_auth_headers, frontdesk_auth_headers
):
    patient, by_admin, _ = await two_screenings_sent_by_others(db_session, env)
    desk = await user_by_email(db_session, "frontdesk@avtest.com")
    try:
        # the tool on, and even screening answers stored as "all" for front desk
        await set_overrides(
            db_session, env["clinic"].id, desk.id,
            {"screening.assign": "all", "screening.view": "all", "screening.refer": "all"},
        )
        for route in PAGE_ROUTES:
            res = await client.get(f"{API}{route.format(pid=patient.id)}", headers=frontdesk_auth_headers)
            assert res.status_code == 403, (route, res.status_code)
        assert (await client.get(f"{API}/psychosocial/sessions/{by_admin}", headers=frontdesk_auth_headers)).status_code == 403
        assert (
            await client.get(f"{API}/patients/{patient.id}/psychosocial/report.pdf", headers=frontdesk_auth_headers)
        ).status_code == 403
    finally:
        await set_overrides(db_session, env["clinic"].id, desk.id, {})


async def test_another_clinic_sees_nothing(client, db_session, env):
    patient, by_admin, _ = await two_screenings_sent_by_others(db_session, env)
    reg = await client.post(
        f"{API}/auth/register",
        json={
            "clinic_name": "Other", "email": f"oc_{uuid.uuid4().hex[:8]}@test.com", "password": "password123",
            "first_name": "O", "last_name": "C",
        },
    )
    headers = {"Authorization": f"Bearer {reg.json()['data']['access_token']}"}
    assert (await client.get(f"{API}/patients/{patient.id}/psychosocial/sessions", headers=headers)).status_code in (403, 404)
    assert (await client.get(f"{API}/patients/{patient.id}/psychosocial/trend", headers=headers)).status_code in (403, 404)
    assert (await client.get(f"{API}/psychosocial/sessions/{by_admin}", headers=headers)).status_code in (403, 404)
    assert (
        await client.get(f"{API}/patients/{patient.id}/psychosocial/report.pdf", headers=headers)
    ).status_code in (403, 404)


async def test_therapist_with_a_none_override_sees_nothing(client, db_session, env, therapist_auth_headers):
    patient, by_admin, _ = await two_screenings_sent_by_others(db_session, env)
    await set_overrides(
        db_session, env["clinic"].id, env["therapist"].id,
        {"screening.assign": "all", "screening.view": "none", "screening.refer": "none"},
    )
    for route in PAGE_ROUTES:
        res = await client.get(f"{API}{route.format(pid=patient.id)}", headers=therapist_auth_headers)
        assert res.status_code == 403, (route, res.status_code)
    assert (await client.get(f"{API}/psychosocial/sessions/{by_admin}", headers=therapist_auth_headers)).status_code == 403
    assert (
        await client.get(f"{API}/patients/{patient.id}/psychosocial/report.pdf", headers=therapist_auth_headers)
    ).status_code == 403


async def test_tool_switched_off_sees_nothing(client, db_session, env, therapist_auth_headers):
    patient, by_admin, _ = await two_screenings_sent_by_others(db_session, env)
    # The tool switch is off (screening.assign none): answers rows do not count without it.
    await set_overrides(
        db_session, env["clinic"].id, env["therapist"].id,
        {"screening.assign": "none", "screening.view": "all", "screening.refer": "all"},
    )
    for route in PAGE_ROUTES:
        res = await client.get(f"{API}{route.format(pid=patient.id)}", headers=therapist_auth_headers)
        assert res.status_code == 403, (route, res.status_code)
    assert (await client.get(f"{API}/psychosocial/sessions/{by_admin}", headers=therapist_auth_headers)).status_code == 403


async def test_explicit_own_row_still_limits_a_therapist_to_their_own_links(
    client, db_session, env, therapist_auth_headers
):
    """A stored "own" row keeps working as before (the read code was not removed)."""

    patient, by_admin, _ = await two_screenings_sent_by_others(db_session, env)
    mine = await insert_completed(db_session, env["clinic"].id, patient.id, env["therapist"].id, "phq9", 5, WHEN)
    await set_overrides(
        db_session, env["clinic"].id, env["therapist"].id,
        {"screening.assign": "all", "screening.view": "own", "screening.refer": "own"},
    )
    listed = await client.get(f"{API}/patients/{patient.id}/psychosocial/sessions", headers=therapist_auth_headers)
    assert listed_session_ids(listed) == {str(mine)}
