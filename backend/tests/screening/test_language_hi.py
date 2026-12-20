"""LANG-HI: a patient who picks Hindi reads the whole screener in Hindi.

Covers: Hindi is complete for PHQ-9, GAD-7 and the consent and is served as
"hi"; the texts are exactly the approved ones; scores do not depend on the
language; a patient can switch language half way; English and the staff side
stay as they were.
"""

from __future__ import annotations

import re
import unicodedata

import pytest
from sqlalchemy import select

from app.models.psychosocial import PsychosocialAssignment
from app.screening import consent as consent_mod
from app.screening.consent import CONSENT_PARAGRAPHS, CONSENT_TEXT_VERSION, CONSENT_TITLE, allowed_versions, consent_for
from app.screening.instruments.translations import TRANSLATIONS, is_complete, localized
from app.screening.registry import get_instrument
from app.screening.scoring import score
from tests.screening.conftest import API
from tests.screening.test_api import answer, answer_all, consent, submit
from tests.screening.test_language import HI_VERSION, screener_for

pytestmark = pytest.mark.asyncio

DEVANAGARI = re.compile("[\u0900-\u097F]")

# The texts of the LANG-HI prompt (18 Dec 2026), copied from the prompt itself,
# not from the code. The code must match them letter by letter.
PHQ9_INSTRUCTIONS = "पिछले 2 सप्ताहों में, आप इन समस्याओं में से किसी से भी कितनी बार परेशान रहे/रही हैं?"
PHQ9_OPTIONS = {
    0: "बिल्कुल नहीं",
    1: "कई दिन",
    2: "आधे से अधिक दिन",
    3: "लगभग हर दिन",
}
PHQ9_ITEMS = {
    "phq9_1": "कुछ करने में बहुत कम दिलचस्पी या मज़ा आना",
    "phq9_2": "उदास, अवसादग्रस्त या निराश महसूस करना",
    "phq9_3": "नींद आने या सोये रहने में परेशानी, या फिर बहुत अधिक सोना",
    "phq9_4": "थकान महसूस करना या बहुत कम ऊर्जा होना",
    "phq9_5": "भूख कम लगना या ज़्यादा खाना",
    "phq9_6": "अपने बारे में बुरा महसूस करना - या ऐसा महसूस करना कि आप नाकाम इंसान हैं और आपने खुद को और अपने परिवार को नीचा दिखाया है",
    "phq9_7": "अखबार पढ़ने या टेलीविज़न देखने जैसी चीज़ों पर ध्यान देने में परेशानी",
    "phq9_8": "इतना धीमे चलना-फिरना या बोलना कि लोगों का ध्यान जाये? या इसका उल्टा - इतना अस्थिर या बेचैन होना कि आप सामान्य से काफ़ी ज़्यादा हिलते-डुलते और चलते-फिरते रहे हैं",
    "phq9_9": "ऐसे विचार कि आप मर जाते तो अच्छा होता या किसी ढंग से ख़ुद को नुक्सान पहुंचाना"
}
DIFFICULTY = "अगर आपने किन्हीं समस्याओं पर निशान लगाया है, तो बतायें कि इन समस्याओं ने आपके लिए काम करना, घर पर चीज़ों की देखभाल करना, या दूसरे लोगों के साथ मेल-जोल रखना कितना मुश्किल किया है?"
DIFFICULTY_OPTIONS = {
    0: "बिल्कुल मुश्किल नहीं",
    1: "थोड़ा-बहुत मुश्किल",
    2: "बहुत मुश्किल",
    3: "बेहद मुश्किल",
}
GAD7_INSTRUCTIONS = "पिछले 2 सप्ताहों के दौरान, आप निम्नलिखित समस्याओं से कितनी बार परेशान हुए?"
GAD7_OPTIONS = {
    0: "बिल्कुल नहीं",
    1: "कई दिनों तक",
    2: "आधे से ज्यादा दिनों तक",
    3: "लगभग रोज़ाना",
}
GAD7_ITEMS = {
    "gad7_1": "बेचैनी, चिंता या तनाव महसूस करना",
    "gad7_2": "चिंता रोकने या नियंत्रित कर सकने में असफल रहना",
    "gad7_3": "विभिन्न चीज़ों के लिए बहुत ज्यादा चिंता करना",
    "gad7_4": "आराम करने में परेशानी",
    "gad7_5": "इतनी ज्यादा बेचैनी, कि स्थिर बैठना मुश्किल हो जाता है",
    "gad7_6": "आसानी से चिढ़ना या खिजना",
    "gad7_7": "डर महसूस होना कि शायद कुछ बहुत बुरा हो सकता है"
}
LICENCE = "Drs. Robert L. Spitzer, Janet B.W. Williams, Kurt Kroenke और सहयोगियों द्वारा Pfizer Inc से शैक्षणिक अनुदान की मदद से विकसित। अनुवादन, प्रतिलिपी तैयार करने, प्रकाशित करने और वितरण के लिये अनुमति की आवश्यकता नहीं है।"
CONSENT_TITLE_HI = "शुरू करने से पहले"
CONSENT_PARAGRAPHS_HI = (
    "आपके फ़िज़ियोथेरेपिस्ट ने आपसे कुछ छोटे सवालों के जवाब माँगे हैं। ये सवाल इस बारे में हैं कि इन दिनों आपको कैसा लग रहा है। तनाव, चिंता और उदासी का असर शरीर की सेहत और ठीक होने पर भी पड़ सकता है। आपके जवाबों से उन्हें आपके इलाज की बेहतर योजना बनाने में मदद मिलेगी।",
    "हम क्या जानकारी लेते हैं: इन सवालों के आपके जवाब और जवाब देने की तारीख।",
    "इसका इस्तेमाल कैसे होता है: आपके जवाबों का स्कोर अपने आप बनता है और सुरक्षित तरीके से आपके फ़िज़ियोथेरेपिस्ट को आपके इलाज के रिकॉर्ड में दिखता है। यह सिर्फ़ शुरुआती जाँच है, जिससे इलाज में मदद मिलती है। इससे किसी बीमारी का पता नहीं चलता।",
    "इसे कौन देख सकता है: आपके जवाब, स्कोर और रिपोर्ट सिर्फ़ आप और आपके क्लिनिक की अधिकृत टीम देख सकते हैं। कोई और इन्हें नहीं देख सकता। आपकी साफ़ अनुमति के बिना यह जानकारी क्लिनिक से बाहर किसी को नहीं दी जाती।",
    "आपकी मर्ज़ी: जवाब देना पूरी तरह आपकी मर्ज़ी है। आप कभी भी रुक सकते हैं और इसी पेज से अपनी सहमति वापस ले सकते हैं। सहमति वापस लेने पर आपको नए सवाल नहीं भेजे जाएँगे। आप अपने फ़िज़ियोथेरेपिस्ट से अपने पुराने जवाब हटाने के लिए भी कभी भी कह सकते हैं।",
)


def _all_hindi_strings():
    for tr in (TRANSLATIONS[("phq9", "1.0.0", "hi")], TRANSLATIONS[("gad7", "1.0.0", "hi")]):
        yield tr.instructions
        yield tr.licence_note
        yield from tr.items.values()
        yield from tr.options.values()
        for labels in tr.item_options.values():
            yield from labels.values()
    hi = consent_mod.CONSENT_TEXTS["hi"]
    yield hi.title
    yield from hi.paragraphs


# ---------------------------------------------------------------------------
# complete and served as "hi"
# ---------------------------------------------------------------------------
async def test_hindi_is_complete_and_served_as_hi():
    for instrument_id in ("phq9", "gad7"):
        instrument = get_instrument(instrument_id, "1.0.0")
        assert is_complete(instrument, TRANSLATIONS[(instrument_id, instrument.version, "hi")])
        shown, language = localized(instrument, "hi")
        assert language == "hi"
        assert all(DEVANAGARI.search(i.text) for i in shown.items)
        assert all(DEVANAGARI.search(o.label) for o in shown.options)
    assert consent_mod.CONSENT_TEXTS["hi"].is_complete()
    assert consent_for("hi") == ("hi", HI_VERSION, consent_mod.CONSENT_TEXTS["hi"])
    # S-D-043: every registry language has a complete text, so each version is allowed.
    assert {CONSENT_TEXT_VERSION, HI_VERSION} <= allowed_versions()


async def test_the_screener_page_is_all_hindi(client, db_session, env, therapist_auth_headers):
    _patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="hi")
    for query in ("", "?lang=hi"):
        data = (await client.get(f"{API}/screener/{token}{query}")).json()["data"]
        assert data["consent"]["language"] == "hi" and data["consent"]["text_version"] == HI_VERSION
        assert data["consent"]["title"] == CONSENT_TITLE_HI
        assert data["consent"]["paragraphs"] == list(CONSENT_PARAGRAPHS_HI)
        phq, gad = (q["instrument"] for q in data["questionnaires"])
        assert phq["language"] == gad["language"] == "hi", query
        assert phq["instructions"] == PHQ9_INSTRUCTIONS and gad["instructions"] == GAD7_INSTRUCTIONS
        assert phq["licence_note"] == gad["licence_note"] == LICENCE
        assert phq["items"][-1]["options"] == [{"value": k, "label": v} for k, v in DIFFICULTY_OPTIONS.items()]
    # The Hindi consent is accepted and stored with the Hindi version.
    ok = await client.post(f"{API}/screener/{token}/consent", json={"text_version": HI_VERSION})
    assert ok.status_code == 200, ok.text


# ---------------------------------------------------------------------------
# letter by letter
# ---------------------------------------------------------------------------
async def test_hindi_texts_equal_the_approved_texts_letter_by_letter():
    phq = TRANSLATIONS[("phq9", "1.0.0", "hi")]
    gad = TRANSLATIONS[("gad7", "1.0.0", "hi")]
    assert phq.instructions == PHQ9_INSTRUCTIONS
    assert phq.options == PHQ9_OPTIONS
    assert phq.items == {**PHQ9_ITEMS, "phq9_difficulty": DIFFICULTY}
    assert phq.item_options == {"phq9_difficulty": DIFFICULTY_OPTIONS}
    assert gad.instructions == GAD7_INSTRUCTIONS
    assert gad.options == GAD7_OPTIONS
    assert gad.items == {**GAD7_ITEMS, "gad7_difficulty": DIFFICULTY}
    assert gad.item_options == {"gad7_difficulty": DIFFICULTY_OPTIONS}
    assert phq.licence_note == gad.licence_note == LICENCE
    hi = consent_mod.CONSENT_TEXTS["hi"]
    assert hi.title == CONSENT_TITLE_HI and hi.paragraphs == CONSENT_PARAGRAPHS_HI
    # the one corrected typo of the published GAD-7 file
    assert gad.items["gad7_4"] == "आराम करने में परेशानी" and "मे " not in gad.items["gad7_4"]
    for text in _all_hindi_strings():
        assert unicodedata.is_normalized("NFC", text), text
        assert text == text.strip() and "  " not in text, text


# ---------------------------------------------------------------------------
# scores do not depend on the language
# ---------------------------------------------------------------------------
ANSWER_SETS = {
    "phq9": ([0] * 9, [1] * 9, [3, 2, 1, 0, 3, 2, 1, 0, 0], [0, 0, 0, 0, 0, 0, 0, 0, 1], [3] * 9, [2, 2, 2, 2, 2, 1, 1, 0, 2]),
    "gad7": ([0] * 7, [1] * 7, [3, 2, 1, 0, 3, 2, 1], [3] * 7, [2, 2, 1, 1, 2, 2, 0]),
}


async def test_same_answers_same_scores_bands_and_question_9_flag_in_hindi():
    for instrument_id, sets in ANSWER_SETS.items():
        english = get_instrument(instrument_id, "1.0.0")
        hindi, language = localized(english, "hi")
        assert language == "hi"
        for values in sets:
            responses = {f"{instrument_id}_{n}": v for n, v in enumerate(values, start=1)}
            assert score(hindi, responses) == score(english, responses), values
        assert hindi.scales == english.scales and hindi.risk_item_rules == english.risk_item_rules
        assert [(i.id, i.number, i.scored) for i in hindi.items] == [(i.id, i.number, i.scored) for i in english.items]
        assert [o.value for o in hindi.options] == [o.value for o in english.options]


async def test_submitted_results_are_the_same_in_hindi_and_english(client, db_session, env, therapist_auth_headers):
    results = {}
    for language in (None, "hi"):
        _patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language=language)
        version = consent_for(language)[1]
        assert (await client.post(f"{API}/screener/{token}/consent", json={"text_version": version})).status_code == 200
        await answer_all(client, token, "phq9", [3, 2, 1, 0, 3, 2, 1, 0, 2])  # question 9 answered
        results[language, "phq9"] = (await submit(client, token, "phq9")).json()["data"]
        await answer_all(client, token, "gad7", [2, 2, 1, 1, 2, 2, 0])
        results[language, "gad7"] = (await submit(client, token, "gad7")).json()["data"]
    assert results[None, "phq9"] == results["hi", "phq9"]
    assert results[None, "gad7"] == results["hi", "gad7"]


# ---------------------------------------------------------------------------
# switching language half way
# ---------------------------------------------------------------------------
async def test_three_answers_in_hindi_then_english_keeps_answers_and_scores_right(
    client, db_session, env, therapist_auth_headers
):
    patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="hi")
    hindi = (await client.get(f"{API}/screener/{token}?lang=hi")).json()["data"]
    assert hindi["consent"]["language"] == "hi" and hindi["questionnaires"][0]["instrument"]["language"] == "hi"
    assert (await client.post(f"{API}/screener/{token}/consent", json={"text_version": HI_VERSION})).status_code == 200
    values = [2, 1, 3, 0, 1, 2, 0, 1, 1]
    for n in (1, 2, 3):
        assert (await answer(client, token, "phq9", f"phq9_{n}", values[n - 1])).status_code == 200

    english = (await client.get(f"{API}/screener/{token}?lang=en")).json()["data"]
    assert english["consent"]["required"] is False  # the Hindi consent counts in English
    phq = english["questionnaires"][0]
    assert phq["instrument"]["language"] == "en"
    assert phq["instrument"]["items"][0]["text"] == get_instrument("phq9", "1.0.0").items[0].text
    assert phq["answers"] == {"phq9_1": 2, "phq9_2": 1, "phq9_3": 3}

    for n in range(4, 10):
        assert (await answer(client, token, "phq9", f"phq9_{n}", values[n - 1])).status_code == 200
    sent = await submit(client, token, "phq9")
    assert sent.status_code == 200, sent.text

    row = await db_session.scalar(select(PsychosocialAssignment).where(PsychosocialAssignment.patient_id == patient.id))
    await db_session.refresh(row, attribute_names=["sessions"])
    session = next(s for s in row.sessions if s.instrument_id == "phq9")
    expected = score(get_instrument("phq9", "1.0.0"), {f"phq9_{n}": v for n, v in enumerate(values, start=1)})
    detail = (await client.get(f"{API}/psychosocial/sessions/{session.id}", headers=therapist_auth_headers)).json()["data"]
    assert expected.scales[0].score == sum(values) == 11
    scale = detail["session"]["scales"][0]
    assert (scale["score"], scale["band_label"], scale["band_level"]) == (11, expected.scales[0].band_label, expected.scales[0].band_level)
    assert detail["session"]["risk_item_flag"] is True  # question 9 answered 1
    assert [r["value"] for r in detail["responses"][:9]] == values


# ---------------------------------------------------------------------------
# English and the staff side stay as they were
# ---------------------------------------------------------------------------
async def test_english_output_is_unchanged(monkeypatch):
    # Bengali stands for "a language without questionnaire texts": its LANG-FORMS entries are removed here.
    for instrument_id in ("phq9", "gad7"):
        monkeypatch.delitem(TRANSLATIONS, (instrument_id, "1.0.0", "bn"), raising=False)
    assert CONSENT_TEXT_VERSION == "2026-12-19.pilot3" and CONSENT_TITLE == "Before you start"
    assert consent_for("en") == ("en", CONSENT_TEXT_VERSION, consent_mod.CONSENT_TEXTS["en"])
    assert consent_mod.CONSENT_TEXTS["en"].paragraphs == CONSENT_PARAGRAPHS
    assert consent_for(None)[:2] == consent_for("xx")[:2] == ("en", CONSENT_TEXT_VERSION)
    for instrument_id in ("phq9", "gad7"):
        instrument = get_instrument(instrument_id, "1.0.0")
        assert localized(instrument, "en") == (instrument, "en")
        assert localized(instrument, None) == (instrument, "en")
        assert localized(instrument, "bn") == (instrument, "en")
        assert not any(DEVANAGARI.search(t) for t in [instrument.instructions, *(i.text for i in instrument.items)])


async def test_staff_result_page_and_pdf_stay_english_for_a_hindi_patient(
    client, db_session, env, therapist_auth_headers, monkeypatch
):
    from app.services import psychosocial_report

    patient, token = await screener_for(client, db_session, env, therapist_auth_headers, language="hi")
    assert (await client.post(f"{API}/screener/{token}/consent", json={"text_version": HI_VERSION})).status_code == 200
    await answer_all(client, token, "phq9", [1] * 9)
    assert (await answer(client, token, "phq9", "phq9_difficulty", 2)).status_code == 200
    assert (await submit(client, token, "phq9")).status_code == 200

    row = await db_session.scalar(select(PsychosocialAssignment).where(PsychosocialAssignment.patient_id == patient.id))
    await db_session.refresh(row, attribute_names=["sessions"])
    phq = next(s for s in row.sessions if s.instrument_id == "phq9")
    detail = (await client.get(f"{API}/psychosocial/sessions/{phq.id}", headers=therapist_auth_headers)).json()["data"]
    english = get_instrument("phq9", "1.0.0")
    assert [r["text"] for r in detail["responses"]] == [i.text for i in english.items]
    assert detail["responses"][0]["answer_label"] == "Several days"
    assert detail["responses"][9]["answer_label"] == "Very difficult"
    assert not DEVANAGARI.search(str(detail))

    seen: list[str] = []
    original = psychosocial_report._render

    def capture(document: str) -> bytes:
        seen.append(document)
        return original(document)

    monkeypatch.setattr(psychosocial_report, "_render", capture)
    pdf = await client.get(f"{API}/patients/{patient.id}/psychosocial/report.pdf", headers=therapist_auth_headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert len(seen) == 1 and "PHQ-9" in seen[0]
    assert not DEVANAGARI.search(seen[0])
