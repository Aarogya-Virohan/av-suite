"""LANG-1: the patient picks a language on the public pages.

Texts that need the founders' or the publisher's approval: Hindi has them
since LANG-HI (tests/screening/test_language_hi.py checks the real texts).
Tests here put in clearly fake placeholder text ("HI-TEST ...") and use
Bengali ("bn") as the language without approved texts. What must hold: English stays word for word, scores do not
depend on language, a half-filled language is never shown, and the stored
consent version tells which wording the patient saw.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.i18n import language_codes, normalize_language, pick_language, texts, translate
from app.models.psychosocial import PsychosocialConsent
from app.screening import consent as consent_mod
from app.screening.consent import (
    CONSENT_PARAGRAPHS,
    CONSENT_TEXT_VERSION,
    CONSENT_TITLE,
    ConsentText,
    allowed_versions,
    consent_for,
    version_for,
)
from app.screening.instruments import translations as tr_mod
from app.screening.instruments.translations import InstrumentTranslation, is_complete, localized
from app.screening.registry import get_instrument
from app.screening.scoring import score
from app.screening.share import RESOURCES, SummaryLine, _PHRASES, resource_texts, summary_line
from tests.i18n_fixtures import production, test_registry  # noqa: F401
from tests.screening.conftest import API, make_patient
from tests.screening.test_api import answer_all, assign, code_of, consent, submit, token_of
from tests.screening.test_share import GAD7_6, PHQ9_18, completed, open_report, report_token, share

pytestmark = pytest.mark.asyncio

HI_VERSION = f"{CONSENT_TEXT_VERSION}-hi"
# S-D-043: every registry language has a complete consent text. The fallback
# tests empty one entry (Bengali) to play a language without a text.
EMPTY = ConsentText("", ())


def all_versions() -> set[str]:
    return {version_for(code) for code in consent_mod.CONSENT_TEXTS}


def fake_hi_consent() -> ConsentText:
    return ConsentText("HI-TEST title", tuple(f"HI-TEST paragraph {n}" for n in range(len(CONSENT_PARAGRAPHS))))


def fake_hi_translation(instrument) -> InstrumentTranslation:
    return InstrumentTranslation(
        instructions="HI-TEST instructions",
        items={i.id: f"HI-TEST {i.id}" for i in instrument.items},
        options={o.value: f"HI-TEST option {o.value}" for o in instrument.options},
        item_options={
            i.id: {o.value: f"HI-TEST own {i.id} {o.value}" for o in i.options}
            for i in instrument.items
            if i.options is not None
        },
    )


async def screener_for(client, db, env, headers, *, language: str | None = None, instruments=("phq9", "gad7")):
    patient = await make_patient(db, env["clinic"].id)
    if language is not None:
        patient.preferred_language = language
        await db.commit()
    res = await assign(client, headers, patient.id, list(instruments))
    return patient, token_of(res)


# ---------------------------------------------------------------------------
# the backend dictionary
# ---------------------------------------------------------------------------
async def test_language_codes_are_cleaned(production, test_registry):
    assert normalize_language("hi-IN") == "hi"
    assert normalize_language(" HI ") == "hi"
    assert normalize_language("en_GB") == "en"
    assert normalize_language("") is None and normalize_language(None) is None
    assert normalize_language("<script>") is None and normalize_language("toolongcode") is None
    assert pick_language("hi") == "hi"
    assert pick_language("ac") == "ac"  # live, so offered
    assert pick_language("aa") == "en"  # in the registry but not live
    assert pick_language("xx") == "en"  # not in the registry


async def test_not_live_language_is_offered_outside_production(test_registry, monkeypatch):
    monkeypatch.setattr("app.i18n.is_production", lambda: False)
    assert pick_language("aa") == "aa"
    assert pick_language("xx") == "en"


async def test_missing_key_falls_back_to_english_for_that_key(monkeypatch):
    key = "phrase.phq9.1"
    en_texts, hi_texts = texts("en", "report"), texts("hi", "report")
    assert translate(key, "hi") == hi_texts[key] != en_texts[key]
    monkeypatch.delitem(hi_texts, key)
    assert translate(key, "hi") == en_texts[key]
    assert translate("phrase.phq9.0", "hi") == hi_texts["phrase.phq9.0"]  # other keys unaffected
    monkeypatch.setitem(hi_texts, key, "   ")
    assert translate(key, "hi") == en_texts[key]  # a blank text counts as missing


async def test_hindi_only_has_keys_english_has_and_english_is_unchanged():
    en_texts = texts("en", "report")
    assert set(texts("hi", "report")) <= set(en_texts)
    for instrument_id, phrases in _PHRASES.items():
        assert phrases == tuple(en_texts[f"phrase.{instrument_id}.{n}"] for n in range(3))
    for r in RESOURCES:
        assert resource_texts(r, None) == (r.title, r.description)
        assert resource_texts(r, "en") == (r.title, r.description)
        assert en_texts[f"resource.{r.key}.title"] == r.title
        assert en_texts[f"resource.{r.key}.description"] == r.description


# ---------------------------------------------------------------------------
# consent versions
# ---------------------------------------------------------------------------
async def test_english_consent_version_and_text_are_exactly_today_s(monkeypatch):
    assert CONSENT_TEXT_VERSION == "2026-12-19.pilot3"
    assert CONSENT_TITLE == "Before you start"
    assert len(CONSENT_PARAGRAPHS) == 5
    assert consent_for(None)[:2] == ("en", CONSENT_TEXT_VERSION)
    assert consent_for("en")[2].paragraphs == CONSENT_PARAGRAPHS
    # Every language is approved (S-D-043), so every version is allowed and Hindi is served in Hindi.
    assert allowed_versions() == all_versions()
    assert consent_for("hi")[:2] == ("hi", HI_VERSION)
    # A language without a text (an emptied entry): asked in Bengali, served English.
    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "bn", EMPTY)
    assert consent_for("bn")[:2] == ("en", CONSENT_TEXT_VERSION)
    assert version_for("bn") not in allowed_versions()


async def test_consent_versions_fit_the_column_and_follow_the_language(monkeypatch):
    assert version_for("en") == CONSENT_TEXT_VERSION
    assert version_for("hi") == HI_VERSION
    assert all(len(version_for(code)) <= 32 for code in language_codes())
    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "hi", fake_hi_consent())
    assert allowed_versions() == all_versions()
    assert consent_for("hi")[0] == "hi" and consent_for("hi")[1] == HI_VERSION


async def test_a_half_filled_language_counts_as_empty(monkeypatch):
    only_title = ConsentText("HI-TEST title", ())
    one_blank = ConsentText("HI-TEST title", ("HI-TEST a",) * 4 + ("  ",))
    for text in (only_title, one_blank, ConsentText("", fake_hi_consent().paragraphs)):
        monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "hi", text)
        assert allowed_versions() == all_versions() - {HI_VERSION}
        assert consent_for("hi")[0] == "en"


async def test_empty_language_version_is_refused_and_english_still_works(
    client, db_session, env, therapist_auth_headers, monkeypatch
):
    # S-D-043: every language has a text now; an emptied Bengali entry plays the empty language.
    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "bn", EMPTY)
    patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="bn")
    refused = await client.post(f"{API}/screener/{token}/consent", json={"text_version": version_for("bn")})
    assert refused.status_code == 409 and code_of(refused) == "CONSENT_TEXT_CHANGED"
    assert (await db_session.scalar(select(PsychosocialConsent).where(PsychosocialConsent.patient_id == patient.id))) is None
    await consent(client, token)  # English, as before
    row = await db_session.scalar(select(PsychosocialConsent).where(PsychosocialConsent.patient_id == patient.id))
    assert row.text_version == CONSENT_TEXT_VERSION


async def test_hindi_consent_is_stored_with_its_own_version_and_counts_for_both(
    client, db_session, env, therapist_auth_headers, monkeypatch
):
    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "hi", fake_hi_consent())
    patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="hi")

    state = (await client.get(f"{API}/screener/{token}")).json()["data"]
    assert state["consent"]["language"] == "hi" and state["consent"]["text_version"] == HI_VERSION
    assert state["consent"]["title"] == "HI-TEST title" and state["consent"]["required"] is True

    ok = await client.post(f"{API}/screener/{token}/consent", json={"text_version": HI_VERSION})
    assert ok.status_code == 200, ok.text
    row = await db_session.scalar(select(PsychosocialConsent).where(PsychosocialConsent.patient_id == patient.id))
    assert row.text_version == HI_VERSION  # the wording the patient saw

    # Hindi consent satisfies the page in either language; nobody is asked twice.
    for query in ("?lang=hi", "?lang=en", ""):
        again = (await client.get(f"{API}/screener/{token}{query}")).json()["data"]
        assert again["consent"]["required"] is False, query

    # And an English consent counts after Hindi text exists (an old record is not outdated).
    other, other_token = await screener_for(client, db_session, env, therapist_auth_headers)
    await consent(client, other_token)
    again = (await client.get(f"{API}/screener/{other_token}?lang=hi")).json()["data"]
    assert again["consent"]["required"] is False
    assert again["consent"]["language"] == "hi"  # text shown follows the language, the record stays English


async def test_withdrawal_row_keeps_storing_the_english_version(client, db_session, env, therapist_auth_headers, monkeypatch):
    """services/psychosocial.py withdraw_consent stores CONSENT_TEXT_VERSION: it marks the current text, not what was read."""
    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "hi", fake_hi_consent())
    patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="hi")
    assert (await client.post(f"{API}/screener/{token}/consent", json={"text_version": HI_VERSION})).status_code == 200
    assert (await client.post(f"{API}/screener/{token}/withdraw")).status_code == 200
    rows = (
        await db_session.scalars(
            select(PsychosocialConsent).where(PsychosocialConsent.patient_id == patient.id).order_by(PsychosocialConsent.recorded_at)
        )
    ).all()
    assert [(r.status, r.text_version) for r in rows] == [("granted", HI_VERSION), ("withdrawn", CONSENT_TEXT_VERSION)]


# ---------------------------------------------------------------------------
# the public pages: language code only, English unchanged
# ---------------------------------------------------------------------------
async def test_old_links_open_in_english_word_for_word(client, db_session, env, therapist_auth_headers):
    _patient, token = await screener_for(client, db_session, env, therapist_auth_headers)
    data = (await client.get(f"{API}/screener/{token}")).json()["data"]
    assert data["preferred_language"] is None
    assert data["consent"]["title"] == CONSENT_TITLE
    assert data["consent"]["paragraphs"] == list(CONSENT_PARAGRAPHS)
    assert data["consent"]["text_version"] == CONSENT_TEXT_VERSION and data["consent"]["language"] == "en"
    phq9 = get_instrument("phq9", data["questionnaires"][0]["instrument"]["version"])
    shown = data["questionnaires"][0]["instrument"]
    assert shown["language"] == "en" and shown["instructions"] == phq9.instructions
    assert [i["text"] for i in shown["items"]] == [i.text for i in phq9.items]
    assert [o["label"] for o in shown["options"]] == [o.label for o in phq9.options]
    assert shown["licence_note"] == phq9.licence_note


async def test_public_response_adds_only_a_language_code(client, db_session, env, therapist_auth_headers):
    _patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="HI-in")
    data = (await client.get(f"{API}/screener/{token}")).json()["data"]
    assert set(data) == {
        "clinic_name", "expires_at", "consent", "questionnaires", "current_instrument_id", "preferred_language",
        # S-D-043: the clinic's phone and one boolean for the support card, nothing about the patient
        "clinic_phone", "show_support_contacts",
    }
    assert data["preferred_language"] == "hi"
    assert set(data["consent"]) == {"required", "text_version", "title", "paragraphs", "language"}
    assert set(data["questionnaires"][0]["instrument"]) == {
        "id", "version", "short_name", "name", "instructions", "options", "items", "licence_note", "language",
    }


async def test_unapproved_language_shows_english_text_and_says_which_language_it_is(
    client, db_session, env, therapist_auth_headers, monkeypatch
):
    # Bengali is the language without official questionnaire texts here: its consent entry is emptied (S-D-043)
    # and its PHQ-9 entry (LANG-FORMS) is removed for this test.
    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "bn", EMPTY)
    for instrument_id in ("phq9", "gad7"):
        monkeypatch.delitem(tr_mod.TRANSLATIONS, (instrument_id, "1.0.0", "bn"), raising=False)
    _patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="bn")
    for query in ("", "?lang=bn", "?lang=bn-IN", "?lang=zz9", "?lang=en"):
        data = (await client.get(f"{API}/screener/{token}{query}")).json()["data"]
        assert data["consent"]["language"] == "en" and data["consent"]["title"] == CONSENT_TITLE, query
        assert {q["instrument"]["language"] for q in data["questionnaires"]} == {"en"}, query
        assert data["preferred_language"] == "bn"


async def test_a_language_without_a_dictionary_is_remembered_but_served_in_english(
    client, db_session, env, therapist_auth_headers, monkeypatch
):
    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "bn", EMPTY)
    _patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="bn")
    data = (await client.get(f"{API}/screener/{token}")).json()["data"]
    assert data["preferred_language"] == "bn" and data["consent"]["language"] == "en"


async def test_official_translation_is_used_only_when_complete(client, db_session, env, therapist_auth_headers, monkeypatch):
    # LANG-HI: Hindi is complete for both now; Bengali has no official texts, so only PHQ-9 gets a fake one.
    # Bengali now has its own GAD-7; remove it here so the test keeps its premise (no Bengali GAD-7).
    monkeypatch.delitem(tr_mod.TRANSLATIONS, ("gad7", "1.0.0", "bn"))
    _patient, token = await screener_for(client, db_session, env, therapist_auth_headers)
    data = (await client.get(f"{API}/screener/{token}")).json()["data"]
    version = data["questionnaires"][0]["instrument"]["version"]
    phq9 = get_instrument("phq9", version)
    full = fake_hi_translation(phq9)

    # one item missing -> the whole questionnaire stays English
    partial = InstrumentTranslation(
        instructions=full.instructions,
        items={k: v for k, v in list(full.items.items())[:-1]},
        options=full.options,
        item_options=full.item_options,
    )
    assert is_complete(phq9, full) and not is_complete(phq9, partial)
    monkeypatch.setitem(tr_mod.TRANSLATIONS, ("phq9", version, "bn"), partial)
    shown = (await client.get(f"{API}/screener/{token}?lang=bn")).json()["data"]["questionnaires"][0]["instrument"]
    assert shown["language"] == "en" and shown["items"][0]["text"] == phq9.items[0].text

    monkeypatch.setitem(tr_mod.TRANSLATIONS, ("phq9", version, "bn"), full)
    data = (await client.get(f"{API}/screener/{token}?lang=bn")).json()["data"]
    phq, gad = (q["instrument"] for q in data["questionnaires"])
    assert phq["language"] == "bn" and phq["instructions"] == "HI-TEST instructions"
    assert [i["text"] for i in phq["items"]] == [f"HI-TEST {i.id}" for i in phq9.items]
    assert [i["id"] for i in phq["items"]] == [i.id for i in phq9.items]  # ids never change
    assert [o["value"] for o in phq["options"]] == [o.value for o in phq9.options]  # values never change
    assert gad["language"] == "en"  # no Bengali GAD-7: each questionnaire is whole in one language
    # English on request, even with Hindi present
    assert (await client.get(f"{API}/screener/{token}?lang=en")).json()["data"]["questionnaires"][0]["instrument"]["language"] == "en"


async def test_scores_do_not_depend_on_language(monkeypatch):
    phq9 = get_instrument("phq9", "1.0.0")
    gad7 = get_instrument("gad7", "1.0.0")
    for instrument, values in ((phq9, PHQ9_18), (gad7, GAD7_6)):
        monkeypatch.setitem(tr_mod.TRANSLATIONS, (instrument.id, instrument.version, "hi"), fake_hi_translation(instrument))
        shown, language = localized(instrument, "hi")
        assert language == "hi" and shown.items[0].text.startswith("HI-TEST")
        responses = {f"{instrument.id}_{n}": v for n, v in enumerate(values, start=1)}
        assert score(shown, responses) == score(instrument, responses)
        assert shown.scales == instrument.scales and shown.risk_item_rules == instrument.risk_item_rules
        assert [(i.id, i.number, i.scored) for i in shown.items] == [(i.id, i.number, i.scored) for i in instrument.items]


async def test_answers_saved_while_reading_hindi_score_the_same(client, db_session, env, therapist_auth_headers, monkeypatch):
    for instrument_id in ("phq9", "gad7"):
        i = get_instrument(instrument_id, "1.0.0")
        monkeypatch.setitem(tr_mod.TRANSLATIONS, (i.id, i.version, "hi"), fake_hi_translation(i))
    results = {}
    for language in (None, "hi"):
        _patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language=language)
        await consent(client, token)
        await answer_all(client, token, "phq9", PHQ9_18)
        sent = await submit(client, token, "phq9")
        results[language] = sent.json()["data"]
    assert results[None] == results["hi"]


async def test_reconsent_page_follows_language(client, db_session, env, therapist_auth_headers, monkeypatch):
    from tests.screening.test_reconsent import request_link, token_from, withdrawn_patient

    patient = await withdrawn_patient(client, db_session, env, therapist_auth_headers)
    patient.preferred_language = "hi"
    await db_session.commit()
    token = token_from(await request_link(client, therapist_auth_headers, patient.id))
    data = (await client.get(f"{API}/screener/reconsent/{token}")).json()["data"]
    # LANG-HI: the approved Hindi text is served.
    assert data["preferred_language"] == "hi" and data["consent"]["language"] == "hi"
    assert data["consent"]["title"] == consent_mod.CONSENT_TEXTS["hi"].title and data["consent"]["text_version"] == HI_VERSION

    monkeypatch.setitem(consent_mod.CONSENT_TEXTS, "hi", fake_hi_consent())
    data = (await client.get(f"{API}/screener/reconsent/{token}")).json()["data"]
    assert data["consent"]["language"] == "hi" and data["consent"]["text_version"] == HI_VERSION
    answered = await client.post(
        f"{API}/screener/reconsent/{token}/answer?lang=hi", json={"accept": True, "text_version": HI_VERSION}
    )
    assert answered.status_code == 200 and answered.json()["data"]["state"] == "granted"
    row = await db_session.scalar(
        select(PsychosocialConsent)
        .where(PsychosocialConsent.patient_id == patient.id, PsychosocialConsent.status == "granted")
        .order_by(PsychosocialConsent.recorded_at.desc())
        .limit(1)
    )
    assert row.text_version == HI_VERSION


# ---------------------------------------------------------------------------
# the shared report
# ---------------------------------------------------------------------------
async def test_report_follows_the_language_and_leaves_staff_text_alone(client, db_session, env, therapist_auth_headers):
    patient, aid = await completed(client, db_session, env, therapist_auth_headers)
    patient.preferred_language = "hi"
    await db_session.commit()
    res = await share(
        client,
        therapist_auth_headers,
        aid,
        advice="Walk daily. आराम करें।",
        custom_links=[{"title": "Walking plan video", "url": "https://www.youtube.com/watch?v=abc"}],
    )
    token = report_token(res)
    assert (await client.get(f"{API}/screener/report/{token}")).json()["data"]["preferred_language"] == "hi"

    english = (await client.post(f"{API}/screener/report/{token}/open?lang=en", json={"birth_year": 1985})).json()["data"]
    hindi = (await client.post(f"{API}/screener/report/{token}/open?lang=hi", json={"birth_year": 1985})).json()["data"]
    default = (await open_report(client, token, 1985)).json()["data"]  # no lang: the saved language

    assert default == hindi
    assert english["summary"][0]["phrase"] == "Elevated indicators of low mood or tiredness."
    assert hindi["summary"][0]["phrase"] == texts("hi", "report")["phrase.phq9.2"]
    # numbers and names are the same in both languages
    strip = lambda d: [(s["short_name"], s["score"], s["max_score"]) for s in d["summary"]]  # noqa: E731
    assert strip(english) == strip(hindi) == [("PHQ-9", 18, 27), ("GAD-7", 6, 21)]
    assert english["resources"][0]["title"] == "Tele-MANAS mental health helpline"
    assert hindi["resources"][0]["title"] == texts("hi", "report")["resource.tele_manas.title"]
    assert [r["phones"] for r in english["resources"]] == [r["phones"] for r in hindi["resources"]]
    assert [r["url"] for r in english["resources"]] == [r["url"] for r in hindi["resources"]]
    # typed by staff: as written, in both
    for report in (english, hindi):
        assert report["advice"] == "Walk daily. आराम करें।"
        assert report["resources"][-1]["title"] == "Walking plan video"


async def test_reopening_for_another_language_is_not_counted_as_a_new_open(client, db_session, env, therapist_auth_headers):
    from sqlalchemy import select

    from app.models.psychosocial import PsychosocialSharedReport

    _patient, aid = await completed(client, db_session, env, therapist_auth_headers)
    token = report_token(await share(client, therapist_auth_headers, aid))

    async def opens() -> int:
        db_session.expire_all()
        row = (await db_session.execute(select(PsychosocialSharedReport))).scalars().one()
        return row.open_count

    assert (await client.post(f"{API}/screener/report/{token}/open?lang=en", json={"birth_year": 1985})).status_code == 200
    assert await opens() == 1
    again = await client.post(f"{API}/screener/report/{token}/open?lang=hi&again=true", json={"birth_year": 1985})
    assert again.status_code == 200
    assert await opens() == 1
    # the birth year is still checked on a repeat
    wrong = await client.post(f"{API}/screener/report/{token}/open?lang=hi&again=true", json={"birth_year": 1990})
    assert wrong.status_code == 403
    assert (await client.post(f"{API}/screener/report/{token}/open", json={"birth_year": 1985})).status_code == 200
    assert await opens() == 2


async def test_first_open_is_counted_and_audited_even_with_again(client, db_session, env, therapist_auth_headers):
    from sqlalchemy import func, select

    from app.models.audit import AuditLog
    from app.models.psychosocial import PsychosocialSharedReport

    _patient, aid = await completed(client, db_session, env, therapist_auth_headers)
    token = report_token(await share(client, therapist_auth_headers, aid))

    async def state() -> tuple[int, int]:
        db_session.expire_all()
        row = (await db_session.execute(select(PsychosocialSharedReport))).scalars().one()
        audits = (
            await db_session.execute(
                select(func.count()).select_from(AuditLog).where(AuditLog.action == "psychosocial.report_opened", AuditLog.entity_id == row.id)
            )
        ).scalar_one()
        return row.open_count, audits

    assert await state() == (0, 0)
    first = await client.post(f"{API}/screener/report/{token}/open?lang=hi&again=true", json={"birth_year": 1985})
    assert first.status_code == 200
    assert await state() == (1, 1)
    # a repeat with again=true is still not a new open
    assert (await client.post(f"{API}/screener/report/{token}/open?lang=en&again=true", json={"birth_year": 1985})).status_code == 200
    assert await state() == (1, 1)


async def test_report_default_is_english_for_a_patient_without_a_language(client, db_session, env, therapist_auth_headers):
    _patient, aid = await completed(client, db_session, env, therapist_auth_headers)
    token = report_token(await share(client, therapist_auth_headers, aid))
    report = (await open_report(client, token, 1985)).json()["data"]
    assert report["summary"][0]["phrase"] == "Elevated indicators of low mood or tiredness."
    assert report["resources"][0]["title"] == "Tele-MANAS mental health helpline"
    assert isinstance(summary_line("gad7", "1.0.0", {f"gad7_{n}": 0 for n in range(1, 8)}), SummaryLine)


# ---------------------------------------------------------------------------
# staff side: only the language code, to pick the WhatsApp wording
# ---------------------------------------------------------------------------
async def test_approved_link_request_carries_the_patient_language(client, db_session, env, therapist_auth_headers):
    from datetime import timedelta

    from sqlalchemy import update

    from app.models.psychosocial import PsychosocialAssignment
    from app.services.psychosocial import utcnow

    patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="hi", instruments=("phq9",))
    await db_session.execute(
        update(PsychosocialAssignment)
        .where(PsychosocialAssignment.patient_id == patient.id)
        .values(expires_at=utcnow() - timedelta(hours=1))
    )
    await db_session.commit()
    assert (await client.post(f"{API}/screener/{token}/request-link")).status_code == 200
    queue = (await client.get(f"{API}/psychosocial/link-requests", headers=therapist_auth_headers)).json()["data"]
    request_id = next(r["id"] for r in queue if r["patient_id"] == str(patient.id))
    approved = await client.post(f"{API}/psychosocial/link-requests/{request_id}/approve", headers=therapist_auth_headers)
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["patient_language"] == "hi"
