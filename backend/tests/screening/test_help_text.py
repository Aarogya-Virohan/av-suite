"""HELP-TEXT lane (S-D-043): support message for every patient, the question 9
flag on the answer call, the clinic phone, consent pilot3 in every language,
and sharing only after the provider explained the result."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog
from app.models.clinic import Clinic
from app.models.psychosocial import PsychosocialConsent
from app.i18n import language_codes
from app.schemas.psychosocial import ReportGateOut
from app.screening import consent as consent_mod
from app.screening.consent import (
    CONSENT_PARAGRAPHS,
    CONSENT_TEXT_VERSION,
    CONSENT_TEXTS,
    ConsentText,
    allowed_versions,
    available_languages,
    consent_for,
    version_for,
)
from app.services import psychosocial_report as report_pdf
from app.services.psychosocial import usable_phone, utcnow
from tests.screening.conftest import API, make_patient
from tests.screening.test_api import answer, answer_all, assign, code_of, consent, submit, token_of
from tests.screening.test_share import GAD7_6, completed, open_report, report_token, share

pytestmark = pytest.mark.asyncio

PHQ9_LOW = [0, 0, 0, 0, 0, 0, 0, 0, 0]
PHQ9_HIGH = [3, 3, 3, 3, 3, 3, 3, 3, 3]


async def _set_clinic_phone(db, clinic_id, phone):
    clinic = await db.get(Clinic, clinic_id)
    clinic.phone = phone
    await db.commit()


async def _open_link(client, db, env, headers, instruments=("phq9", "gad7")):
    patient = await make_patient(db, env["clinic"].id)
    token = token_of(await assign(client, headers, patient.id, list(instruments)))
    await consent(client, token)
    return patient, token


# ---------------------------------------------------------------------------
# the question 9 flag
# ---------------------------------------------------------------------------
async def test_question_9_at_1_sets_the_flag_on_the_answer_call_and_after_a_reload(
    client, db_session, env, therapist_auth_headers
):
    _, token = await _open_link(client, db_session, env, therapist_auth_headers)
    before = (await client.get(f"{API}/screener/{token}")).json()["data"]
    assert before["show_support_contacts"] is False
    for n in range(1, 9):
        res = await answer(client, token, "phq9", f"phq9_{n}", 0)
        assert res.json()["data"]["show_support_contacts"] is False
    nine = await answer(client, token, "phq9", "phq9_9", 1)
    assert nine.status_code == 200 and nine.json()["data"]["show_support_contacts"] is True
    # reload: from the saved answers
    assert (await client.get(f"{API}/screener/{token}")).json()["data"]["show_support_contacts"] is True
    # it stays for the rest of the form, also on the next questionnaire
    await submit(client, token, "phq9")
    first_gad = await answer(client, token, "gad7", "gad7_1", 0)
    assert first_gad.json()["data"]["show_support_contacts"] is True
    assert (await client.get(f"{API}/screener/{token}")).json()["data"]["show_support_contacts"] is True


async def test_question_9_at_0_does_not_set_the_flag(client, db_session, env, therapist_auth_headers):
    _, token = await _open_link(client, db_session, env, therapist_auth_headers)
    for n, v in enumerate(PHQ9_HIGH[:8], start=1):
        assert (await answer(client, token, "phq9", f"phq9_{n}", v)).json()["data"]["show_support_contacts"] is False
    nine = await answer(client, token, "phq9", "phq9_9", 0)
    assert nine.json()["data"]["show_support_contacts"] is False
    assert (await client.get(f"{API}/screener/{token}")).json()["data"]["show_support_contacts"] is False


async def test_the_flag_never_reveals_more_than_a_boolean(client, db_session, env, therapist_auth_headers):
    _, token = await _open_link(client, db_session, env, therapist_auth_headers)
    res = await answer(client, token, "phq9", "phq9_1", 0)
    assert set(res.json()["data"]) == {
        "instrument_id", "answered_count", "total_items", "next_item_id", "ready_to_submit", "show_support_contacts",
    }


# ---------------------------------------------------------------------------
# clinic phone
# ---------------------------------------------------------------------------
async def test_usable_phone_keeps_digits_and_a_leading_plus():
    assert usable_phone("+91 98765-43210") == "+919876543210"
    assert usable_phone("011 2345 6789") == "01123456789"
    assert usable_phone(None) is None
    assert usable_phone("") is None
    assert usable_phone("call reception") is None
    assert usable_phone("12345") is None
    assert usable_phone("1" * 16) is None


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        # spaced for reading on the server (S-D-043, G14); the page builds the tel: link from it
        ("+919876543210", "+91 98765 43210"),
        ("+91-98765-43210", "+91 98765 43210"),
        (None, None),
        ("", None),
        ("ask at desk", None),
        ("12345", None),
    ],
)
async def test_clinic_phone_present_empty_and_unusable(
    client, db_session, env, therapist_auth_headers, stored, expected
):
    await _set_clinic_phone(db_session, env["clinic"].id, stored)
    _, token = await _open_link(client, db_session, env, therapist_auth_headers)
    assert (await client.get(f"{API}/screener/{token}")).json()["data"]["clinic_phone"] == expected

    _, aid = await completed(client, db_session, env, therapist_auth_headers, dob=None)
    rtoken = report_token(await share(client, therapist_auth_headers, aid))
    gate = (await client.get(f"{API}/screener/report/{rtoken}")).json()["data"]
    assert "clinic_phone" not in gate
    opened = (await open_report(client, rtoken)).json()["data"]
    assert opened["clinic_phone"] == expected


async def test_report_gate_is_unchanged():
    assert set(ReportGateOut.model_fields) == {"clinic_name", "needs_birth_year", "preferred_language"}


def test_summary_pdf_support_line_with_and_without_phone():
    with_phone = report_pdf.support_line("Sunrise Physio", "+91 98765 43210")
    assert with_phone == (
        "Support is always available to you. For any question, or if you do not feel well, please contact your "
        "healthcare provider at Sunrise Physio, +91 98765 43210. If you would like to talk to someone at any time, "
        "Tele-MANAS (14416) is a free mental health helpline, open 24 hours. In an emergency, call 112."
    )
    for phone in (None, "", "reception"):
        assert report_pdf.support_line("Sunrise Physio", phone) == (
            "Support is always available to you. For any question, or if you do not feel well, please contact your "
            "healthcare provider at Sunrise Physio. If you would like to talk to someone at any time, "
            "Tele-MANAS (14416) is a free mental health helpline, open 24 hours. In an emergency, call 112."
        )


# ---------------------------------------------------------------------------
# the same message for a low and a high score
# ---------------------------------------------------------------------------
async def test_same_page_data_for_a_low_and_a_high_score(client, db_session, env, therapist_auth_headers):
    """The end-of-form card comes from the page itself; the server gives the same
    contact data whatever the score, and nothing about the score."""
    await _set_clinic_phone(db_session, env["clinic"].id, "+919876543210")
    seen = []
    for values in (PHQ9_LOW, PHQ9_HIGH):
        _, token = await _open_link(client, db_session, env, therapist_auth_headers, instruments=("phq9",))
        await answer_all(client, token, "phq9", values)
        done = (await submit(client, token, "phq9")).json()["data"]
        assert done["assignment_complete"] is True
        page = await client.get(f"{API}/screener/{token}")
        assert page.status_code == 409 and code_of(page) == "ALREADY_COMPLETED"
        seen.append(done)
    for out in seen:
        assert "score" not in out and set(out) == {
            "instrument_id", "assignment_complete", "next_instrument_id", "show_referral_message", "show_support_contacts",
        }


# ---------------------------------------------------------------------------
# share only after explaining
# ---------------------------------------------------------------------------
async def test_share_is_refused_without_the_tick(client, db_session, env, therapist_auth_headers):
    _, aid = await completed(client, db_session, env, therapist_auth_headers)
    for body in ({}, {"explained": False}):
        res = await client.post(
            f"{API}/psychosocial/assignments/{aid}/share",
            json={"advice": "We discussed this today.", **body},
            headers=therapist_auth_headers,
        )
        assert res.status_code == 422 and code_of(res) == "EXPLAIN_FIRST", res.text
        assert "Please confirm that you explained this result to the patient." in res.text
    events = (await db_session.scalars(select(AuditLog).where(AuditLog.action == "psychosocial.report_shared"))).all()
    assert [e for e in events if (e.details or {}).get("assignment_id") == aid] == []


async def test_share_with_the_tick_is_audited(client, db_session, env, therapist_auth_headers):
    _, aid = await completed(client, db_session, env, therapist_auth_headers)
    res = await share(client, therapist_auth_headers, aid, explained=True)
    assert res.status_code == 201, res.text
    sid = uuid.UUID(res.json()["data"]["share"]["id"])
    event = await db_session.scalar(select(AuditLog).where(AuditLog.entity_id == sid))
    assert event.action == "psychosocial.report_shared" and event.details["explained"] is True


# ---------------------------------------------------------------------------
# consent pilot3
# ---------------------------------------------------------------------------
async def test_a_pilot2_consent_asks_again(client, db_session, env, therapist_auth_headers):
    assert CONSENT_TEXT_VERSION == "2026-12-19.pilot3"
    for old in ("2026-12-09.pilot2", "2026-12-09.pilot2-hi"):
        patient = await make_patient(db_session, env["clinic"].id)
        token = token_of(await assign(client, therapist_auth_headers, patient.id, ["phq9"]))
        db_session.add(
            PsychosocialConsent(
                id=uuid.uuid4(),
                clinic_id=env["clinic"].id,
                patient_id=patient.id,
                status="granted",
                text_version=old,
                recorded_at=utcnow(),
            )
        )
        await db_session.commit()
        data = (await client.get(f"{API}/screener/{token}")).json()["data"]
        assert data["consent"]["required"] is True, old
        blocked = await answer(client, token, "phq9", "phq9_1", 0)
        assert blocked.status_code == 403 and code_of(blocked) == "CONSENT_REQUIRED"


async def test_a_yes_in_one_language_counts_for_the_others(client, db_session, env, therapist_auth_headers):
    patient = await make_patient(db_session, env["clinic"].id)
    token = token_of(await assign(client, therapist_auth_headers, patient.id, ["phq9"]))
    ok = await client.post(f"{API}/screener/{token}/consent", json={"text_version": version_for("hi")})
    assert ok.status_code == 200, ok.text
    for query in ("", "?lang=en", "?lang=hi", "?lang=ta", "?lang=ur"):
        again = (await client.get(f"{API}/screener/{token}{query}")).json()["data"]
        assert again["consent"]["required"] is False, query
    assert (await answer(client, token, "phq9", "phq9_1", 0)).status_code == 200


async def test_every_consent_text_is_complete():
    assert set(available_languages()) == set(language_codes()) == set(CONSENT_TEXTS)
    english = CONSENT_TEXTS["en"]
    assert english.paragraphs[3] == (
        "Who can see it: Only you and the authorised team at your clinic can see your answers, scores and report. "
        "Others cannot see them. Your information is never shared with anyone outside your provider's practice "
        "without your explicit permission."
    )
    assert CONSENT_PARAGRAPHS == english.paragraphs
    assert CONSENT_TEXTS["hi"].paragraphs[3] == (
        "इसे कौन देख सकता है: आपके जवाब, स्कोर और रिपोर्ट सिर्फ़ आप और आपके क्लिनिक की अधिकृत टीम देख सकते हैं। "
        "कोई और इन्हें नहीं देख सकता। आपकी साफ़ अनुमति के बिना यह जानकारी क्लिनिक से बाहर किसी को नहीं दी जाती।"
    )
    for code, text in CONSENT_TEXTS.items():
        assert text.is_complete(), code
        assert len(set(text.paragraphs)) == len(CONSENT_PARAGRAPHS), code
        assert all(len(p) > 20 for p in text.paragraphs), code
        if code != "en":
            assert text.paragraphs != english.paragraphs and text.title != english.title, code
        # who can see it keeps the clinic, and the emergency text is not in the consent
        assert len(version_for(code)) <= 32
    assert allowed_versions() == {version_for(c) for c in CONSENT_TEXTS}


async def test_old_texts_are_gone():
    text = " ".join(" ".join(t.paragraphs) for t in CONSENT_TEXTS.values())
    assert "Only your treating healthcare provider" not in text
    assert "Front desk staff" not in text


async def test_a_language_without_a_complete_text_falls_back_to_english(monkeypatch):
    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "hi", ConsentText("", ()))
    assert consent_for("hi")[:2] == ("en", CONSENT_TEXT_VERSION)
    assert version_for("hi") not in allowed_versions()


async def test_gad7_only_link_still_has_no_flag(client, db_session, env, therapist_auth_headers):
    _, token = await _open_link(client, db_session, env, therapist_auth_headers, instruments=("gad7",))
    for n, v in enumerate(GAD7_6, start=1):
        res = await answer(client, token, "gad7", f"gad7_{n}", v)
        assert res.json()["data"]["show_support_contacts"] is False
