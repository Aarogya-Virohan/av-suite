"""Translated exercise texts on the prescription PDF (EL-D-023).

A translation prints only while it fits the English text. In every other case
the English prints, and an English PDF never looks for one. The texts here are
invented for the tests.
"""

from __future__ import annotations

import html as htmllib
import io
import logging
import re
import uuid

import pytest
from httpx import AsyncClient
from pypdf import PdfReader
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app import i18n
from app.core.config import settings
from app.models.exercise import Exercise
from app.models.exercise_translation import ExerciseTranslation
from app.models.prescription import Prescription
from app.services import exercise_translations, prescription_service
from app.services.exercise_text_hash import source_hash
from app.services.instruction_points import instruction_points
from app.services.pdf_text import label
from app.services.prescription_pdf import (
    BODY_PART_KEYS,
    RxDoc,
    RxItem,
    _render,
    build_prescription_html,
)
from tests.test_prescription_pdf import _FakeStorage, _setup

API = settings.API_V1_PREFIX
LANGS = [code for code in i18n.language_codes() if code != "en"]
TEXTS = {
    "hi": [("SLR यानी सीधा पैर उठाना", "पीठ के बल लेटें। पैर धीरे उठाएँ।"), ("पुल", "कूल्हे उठाएँ।"), ("ग्लाइड", "थेरेपिस्ट करते हैं।")],
    "ur": [("سیدھی ٹانگ اٹھانا", "کمر کے بل لیٹیں۔ ٹانگ آہستہ اٹھائیں۔"), ("پل", "کولہے اٹھائیں۔"), ("گلائیڈ", "تھراپسٹ کرتے ہیں۔")],
}
ENGLISH = [
    ("Straight leg raise", "Lie on your back. Lift the leg slowly.", "Hip", "PATIENT"),
    ("Bridge", "Lift the hips.", "Lower Back", "PATIENT"),
    ("PA glide", "The therapist glides the joint.", "Thoracic", "BLOCKED"),
]


def _line(lang: str) -> str:
    return htmllib.escape(label("rx.autoTranslated", lang))


# ------------------------------------------------------------------ the hash


def test_the_hash_is_fixed_and_an_empty_description_is_a_missing_one() -> None:
    # Files made by the tool hold this value: it must never change.
    assert source_hash("Bridge", "Lift the hips.") == (
        "a608d5a6e74392604eb58b02c4f3997ab769cfdf197c9cdc18d4125c6c26789c"
    )
    assert source_hash("Bridge", None) == source_hash("Bridge", "") == source_hash("Bridge", " \n")
    different = {source_hash(*t) for t in (("Bridge", None), ("Bridge", "a"), ("Bridgea", None), ("bridge", None), ("Bridge", "a "))}
    assert len(different) == 5


# ------------------------------------------------------------------ body parts


def _html(lang: str, **over) -> str:
    row = dict(title="Bridge", body_part="Hip", instructions="Lift.", sets=3, reps=10, hold=0, frequency="Daily",
               note=None, image_url=None)
    return build_prescription_html(RxDoc(
        rx_id="1" * 32, clinic_name="Grove", physio_name="Asha", patient_name="Priya", patient_phone=None,
        patient_dob=None, prescribed_on=None, physio_notes=None, items=[RxItem(**{**row, **over})], lang=lang))


def _part(page: str) -> str:
    return htmllib.unescape(re.sub(r"<[^>]+>", "", re.search(r'class="ex-part">(.*?)</p>', page).group(1)))


@pytest.mark.parametrize("lang", LANGS)
def test_every_body_part_has_a_label_in_every_language(lang: str) -> None:
    own = i18n.texts(lang, "pdf")
    assert len(BODY_PART_KEYS) == 28
    for stored, key in BODY_PART_KEYS.items():
        assert own[key].strip()
        assert label(key, "en").lower() == stored
        assert _part(_html(lang, body_part=label(key, "en"))) == own[key]
    assert _part(_html(lang, body_part="Left big toe")) == "Left big toe"
    assert _part(_html(lang, part_as_written=True)) == "Hip"


def test_every_body_part_of_the_library_is_known() -> None:
    """The 27 values of the global exercises (production, 25 Dec 2026) and "General"."""
    values = (
        "Whole body|Shoulder|Hip|Hand|Lower Back|Knee|Balance & Gait|Ankle & Foot|Neck|Thoracic|Pelvis|Elbow|"
        "Cardiopulmonary|Neuro|Sports|Jaw|Vestibular|Respiratory|General Strength|Paediatric|"
        "Mobility & Flexibility|Older Adult|Post-op Rehab|Upper Back|Arms|Face|Legs|General"
    ).split("|")
    assert {v.lower() for v in values} == set(BODY_PART_KEYS)
    for value in values:
        assert _part(_html("en", body_part=value)) == value


def test_the_line_never_claims_a_check() -> None:
    line = label("rx.autoTranslated", "en")
    assert line == ("Exercise texts were translated automatically. "
                    "If something is unclear, ask your physiotherapist.")
    assert all(i18n.texts(lang, "pdf")["rx.autoTranslated"] != line for lang in LANGS)


def test_names_are_escaped_and_the_photo_line_has_the_translated_name_only() -> None:
    page = _html("hi", translated_title="<b>पुल</b> SLR", translated_instructions="<i>उठाएँ</i>",
                 photo_srcs=["data:x"], photo_angles=["front"])
    assert "<b>पुल" not in page and "<i>उठाएँ" not in page
    photo = re.search(r'class="cp-title">(.*?)</p>', page).group(1)
    assert "&lt;b&gt;पुल&lt;/b&gt; SLR" in photo and "Bridge" not in photo


def test_an_urdu_text_that_begins_with_a_latin_word_still_runs_right_to_left() -> None:
    page = _html("ur", translated_title="SLR یعنی سیدھی ٹانگ", translated_instructions="SLR آہستہ کریں۔")
    assert '<bdi dir="rtl">SLR یعنی سیدھی ٹانگ</bdi>' in page
    assert '<p class="ex-instr">SLR آہستہ کریں۔</p>' in page
    assert '<p class="ex-en"><bdi dir="ltr">Bridge</bdi></p>' in page


def test_a_name_that_stayed_english_prints_once() -> None:
    page = _html("hi", title="Nordic hamstring", translated_title="Nordic hamstring", translated_instructions="घुटने टेकें।")
    assert page.count("Nordic hamstring") == 1 and 'class="ex-en"' not in page


# ------------------------------------------------------------------ through the API


@pytest.fixture
def printed(monkeypatch: pytest.MonkeyPatch) -> list[RxDoc]:
    docs: list[RxDoc] = []

    async def render(doc: RxDoc) -> bytes:
        docs.append(doc)
        return b"%PDF-"

    monkeypatch.setattr(prescription_service, "render_prescription_pdf", render)
    monkeypatch.setattr(prescription_service, "_storage_client", lambda s=_FakeStorage(): s)
    return docs


class Case:
    """A prescription with two home exercises and one in-clinic exercise of the library."""

    def __init__(self, client, db, headers, patient, own, exercises, docs):
        self.client, self.db, self.headers, self.patient = client, db, headers, patient
        self.own, self.exercises, self.docs = own, exercises, docs
        self.rx_id = ""

    async def page(self, lang: str) -> str:
        if not self.rx_id:
            r = await self.client.post(f"{API}/prescriptions", headers=self.headers, json={
                "patient_id": str(self.patient.id),
                "items": [{"exercise_id": str(e.id)} for e in self.exercises]})
            assert r.status_code == 201, r.text
            self.rx_id = r.json()["data"]["id"]
        self.patient.preferred_language = lang
        await self.db.commit()
        r = await self.client.post(f"{API}/prescriptions/{self.rx_id}/pdf", headers=self.headers)
        assert r.status_code == 200, r.text
        return build_prescription_html(self.docs[-1])

    async def translate(self, lang: str, *rows: int, **over) -> None:
        for n in rows:
            ex, (title, description) = self.exercises[n], TEXTS[lang][n]
            values = {"title": title, "description": description,
                      "source_hash": source_hash(ex.title, ex.description), **over}
            self.db.add(ExerciseTranslation(exercise_id=ex.id, lang=lang, **values))
        await self.db.commit()


@pytest.fixture
async def case(client: AsyncClient, db_session: AsyncSession, printed) -> Case:
    _clinic, _user, patient, own, headers = await _setup(db_session)
    exercises = [Exercise(title=t, description=d, body_part=b, rx_mode=m) for t, d, b, m in ENGLISH]
    db_session.add_all(exercises)
    await db_session.commit()
    return Case(client, db_session, headers, patient, own, exercises, printed)


def _prints(page: str, description: str) -> bool:
    """Every point of the text stands on the page, in order; False when none does (EL-D-024)."""
    points = instruction_points(description)
    if not any(point in page for point in points):
        return False
    at = 0
    for point in points:
        at = page.index(point, at) + len(point)
    return True


def _shows(page: str, lang: str, n: int, translated: bool) -> None:
    title, description = TEXTS[lang][n]
    english_title, english_description, _part_, mode = ENGLISH[n]
    assert (title in page) is translated
    assert english_title in page  # small under the translated name, or as the name
    if mode == "BLOCKED":
        assert description not in page and english_description not in page
    else:
        assert _prints(page, description) is translated
        assert _prints(page, english_description) is not translated


async def _is_english_but_for_the_parts(case: Case, page: str, lang: str) -> None:
    for n in range(3):
        _shows(page, lang, n, False)
    assert _line(lang) not in page and "ex-en" not in page and "auto-tr" not in page
    assert label("rx.part.hip", lang) in page and label("rx.part.lowerBack", lang) in page


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["hi", "ur"])
async def test_empty_table(case: Case, lang: str) -> None:
    await _is_english_but_for_the_parts(case, await case.page(lang), lang)


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["hi", "ur"])
async def test_all_translated(case: Case, lang: str) -> None:
    await case.translate(lang, 0, 1, 2)
    page = await case.page(lang)
    for n in range(3):
        _shows(page, lang, n, True)
    assert page.count('class="ex-en"') == 3
    assert page.count(_line(lang)) == 1
    clinic = page[page.index('<div class="in-clinic">'):page.index('<div class="closing">')]
    assert TEXTS[lang][2][0] in clinic and "PA glide" in clinic
    assert page.index(TEXTS[lang][0][0]) < page.index("Straight leg raise")
    assert page.index(label("rx.safety.4", lang)[:20]) < page.index(_line(lang))


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["hi", "ur"])
async def test_half_translated(case: Case, lang: str) -> None:
    await case.translate(lang, 1)
    page = await case.page(lang)
    for n in range(3):
        _shows(page, lang, n, n == 1)
    assert page.count('class="ex-en"') == 1 and _line(lang) in page


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["hi", "ur"])
async def test_only_the_in_clinic_row_translated_still_prints_the_line(case: Case, lang: str) -> None:
    await case.translate(lang, 2)
    page = await case.page(lang)
    _shows(page, lang, 2, True)
    assert _line(lang) in page


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["hi", "ur"])
@pytest.mark.parametrize("over", [
    {"source_hash": source_hash("Old name", "Old text")},
    {"description": None}, {"description": ""}, {"description": "  "}, {"title": " "},
])
async def test_a_translation_that_does_not_fit_prints_english(case: Case, lang: str, over: dict) -> None:
    await case.translate(lang, 0, 1, 2, **over)
    await _is_english_but_for_the_parts(case, await case.page(lang), lang)


@pytest.mark.asyncio
async def test_a_changed_english_text_switches_its_translation_off(case: Case) -> None:
    await case.translate("hi", 0, 1)
    case.exercises[0].description = "Lie on your side. Lift the leg slowly."
    page = await case.page("hi")
    assert TEXTS["hi"][0][0] not in page and "Lie on your side." in page
    _shows(page, "hi", 1, True)


@pytest.mark.asyncio
async def test_without_english_instructions_only_the_name_prints(case: Case) -> None:
    case.exercises[0].description = None
    await case.translate("hi", 0)  # the row still brings a text the English does not have
    page = await case.page("hi")
    assert TEXTS["hi"][0][0] in page and not _prints(page, TEXTS["hi"][0][1])


@pytest.mark.asyncio
async def test_another_language_is_not_used(case: Case) -> None:
    await case.translate("ur", 0, 1, 2)
    await _is_english_but_for_the_parts(case, await case.page("hi"), "hi")


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["hi", "ur"])
async def test_a_clinics_own_exercise_prints_as_written(case: Case, lang: str) -> None:
    case.exercises = [case.own]  # "Bridge", "Hip"
    case.db.add(ExerciseTranslation(exercise_id=case.own.id, lang=lang, title="अनुवाद",
                                    source_hash=source_hash(case.own.title, case.own.description)))
    page = await case.page(lang)
    assert "अनुवाद" not in page and _line(lang) not in page
    assert _part(page) == "Hip" and "Bridge" in page


class _Queries:
    """The statements that read exercise_translations."""

    def __init__(self, db: AsyncSession):
        self.engine, self.seen = db.bind.sync_engine, []

    def _see(self, _conn, _cursor, statement, *_rest):
        if "exercise_translations" in statement:
            self.seen.append(statement)

    def __enter__(self):
        event.listen(self.engine, "before_cursor_execute", self._see)
        return self.seen

    def __exit__(self, *_):
        event.remove(self.engine, "before_cursor_execute", self._see)


@pytest.mark.asyncio
async def test_one_query_in_another_language_and_none_for_english(case: Case) -> None:
    empty = await case.page("en")
    await case.translate("hi", 0, 1, 2)
    with _Queries(case.db) as seen:
        assert await case.page("en") == empty
        assert seen == []
        await case.page("hi")
        assert len(seen) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["hi", "ur"])
async def test_a_database_error_prints_english_and_the_pdf_is_saved(case: Case, lang: str, caplog) -> None:
    await case.translate(lang, 0, 1, 2)
    await case.page("en")
    await case.db.execute(text("ALTER TABLE exercise_translations RENAME COLUMN source_hash TO gone"))
    await case.db.commit()
    try:
        rx = await case.db.get(Prescription, uuid.UUID(case.rx_id))
        rx.pdf_key = None
        with caplog.at_level(logging.WARNING):
            page = await case.page(lang)
        await _is_english_but_for_the_parts(case, page, lang)
        await case.db.commit()  # the transaction was still usable
        assert await case.db.scalar(select(Prescription.pdf_key).where(Prescription.id == rx.id))
        logged = [r.getMessage() for r in caplog.records if r.name == exercise_translations.__name__]
        assert logged == ["Exercise translations not loaded, English is printed: ProgrammingError"]
        assert "Priya" not in caplog.text and "Sharma" not in caplog.text
    finally:
        await case.db.rollback()
        await case.db.execute(text("ALTER TABLE exercise_translations RENAME COLUMN gone TO source_hash"))
        await case.db.commit()


# ------------------------------------------------------------------ rendered

SENTENCE = {
    "hi": "दूसरे पैर को धीरे-धीरे ऊपर उठाएँ और वहीं रोकें, फिर नीचे लाएँ। ",
    "ta": "மற்ற காலை மெதுவாக மேலே உயர்த்தி அங்கேயே பிடித்துக்கொள்ளுங்கள். ",
    "ur": "دوسری ٹانگ کو آہستہ آہستہ اوپر اٹھائیں اور وہیں روکیں، پھر نیچے لائیں۔ ",
}


def _cards_per_page(lang: str, length: int) -> list[int]:
    items = [RxItem(
        title=f"Exercise Q{n}", body_part="Knee", instructions="Lift.", sets=3, reps=10, hold=5, frequency="Daily",
        note=None, image_url=None, translated_title=f"{SENTENCE[lang][:20]} Z{n}",
        translated_instructions=(SENTENCE[lang] * 20)[:length] + f" END{n}") for n in range(6)]
    page = build_prescription_html(RxDoc(
        rx_id="1" * 32, clinic_name="Grove", physio_name="Asha", patient_name="Priya", patient_phone=None,
        patient_dob=None, prescribed_on=None, physio_notes=None, items=items, lang=lang))
    pages = [p.extract_text() for p in PdfReader(io.BytesIO(_render(page))).pages]
    for n in range(6):  # name, English name and the end of the text stand on one page
        assert [all(mark in p for mark in (f"Z{n}", f"Q{n}", f"END{n}")) for p in pages].count(True) == 1
    return [sum(f"END{n}" in p for n in range(6)) for p in pages]


@pytest.mark.parametrize("lang", ["hi", "ta", "ur"])
def test_three_on_a_page_where_the_text_allows_it_else_fewer(lang: str) -> None:
    assert _cards_per_page(lang, 80)[:2] == [3, 3]
    long = _cards_per_page(lang, 600)
    assert sum(long) == 6 and 1 <= max(long) < 3
