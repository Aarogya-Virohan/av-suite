"""The bullet rule for exercise instructions (EL-D-024).

CASES is the same list as in frontend/exercise-library/src/lib/instruction-points.test.ts.
"""

from __future__ import annotations

import asyncpg
import pytest

from app.services.instruction_points import instruction_points
from app.services.prescription_pdf import RxDoc, RxItem, build_prescription_html
from tests.test_cred_migration import _drop_db, _make_db
from tests.test_payments_migration import _source
from tests.test_s2_migration import _alembic

CASES: list[tuple[str, str, list[str]]] = [
    ("full stop", "Lie on your back. Lift the leg.", ["Lie on your back.", "Lift the leg."]),
    ("exclamation and question mark", "Keep going! Does it hurt? Stop at once.", ["Keep going!", "Does it hurt?", "Stop at once."]),
    ("Hindi", "पीठ के बल लेटें। पैर धीरे उठाएँ।", ["पीठ के बल लेटें।", "पैर धीरे उठाएँ।"]),
    ("Tamil", "நேராகப் படுக்கவும். காலை மெதுவாக உயர்த்தவும்.", ["நேராகப் படுக்கவும்.", "காலை மெதுவாக உயர்த்தவும்."]),
    ("Urdu", "کمر کے بل لیٹیں۔ کیا درد ہے؟ ٹانگ آہستہ اٹھائیں۔", ["کمر کے بل لیٹیں۔", "کیا درد ہے؟", "ٹانگ آہستہ اٹھائیں۔"]),
    ("no white space after the mark", "Lie down.Lift the leg.", ["Lie down.Lift the leg."]),
    ("line break", "Lie on your back\nLift the leg", ["Lie on your back", "Lift the leg"]),
    ("Windows line break and an empty line", "Lie on your back.\r\n\r\nLift the leg.", ["Lie on your back.", "Lift the leg."]),
    ("line break before a small letter", "Lie on your back with\nknees bent. Lift the leg.", ["Lie on your back with\nknees bent.", "Lift the leg."]),
    ("e.g.", "Hold a support, e.g. A chair. Stand tall.", ["Hold a support, e.g. A chair.", "Stand tall."]),
    ("i.e. in a bracket", "Use the good side (i.e. The left). Stand tall.", ["Use the good side (i.e. The left).", "Stand tall."]),
    ("approx.", "Bend approx. 30 degrees. Stand tall.", ["Bend approx. 30 degrees.", "Stand tall."]),
    ("vs.", "Feel left vs. Right side. Stand tall.", ["Feel left vs. Right side.", "Stand tall."]),
    ("etc.", "Use a towel, belt etc. Pull it gently.", ["Use a towel, belt etc. Pull it gently."]),
    ("no.", "Use band No. 3 today. Stand tall.", ["Use band No. 3 today.", "Stand tall."]),
    ("a word that only ends like a short form", "Sit at the piano. Stand up tall.", ["Sit at the piano.", "Stand up tall."]),
    ("number with a dot", "Repeat it 10. Rest for a minute. Stand tall.", ["Repeat it 10. Rest for a minute.", "Stand tall."]),
    ("a name that ends in a number", "Press on L5. Breathe out slowly.", ["Press on L5.", "Breathe out slowly."]),
    ("small letter after the dot", "Lift the leg. then lower it. Stand tall.", ["Lift the leg. then lower it.", "Stand tall."]),
    ("2.5", "Hold a 2.5 kg weight. Lift it 2.5 cm.", ["Hold a 2.5 kg weight.", "Lift it 2.5 cm."]),
    ("one word joins the one before", "Lift the leg. Hold. Relax. Lower it slowly.", ["Lift the leg. Hold. Relax.", "Lower it slowly."]),
    ("one word first", "Relax. Lift the leg.", ["Relax.", "Lift the leg."]),
    ("one word last", "Lift the leg. Hold.", ["Lift the leg. Hold."]),
    ("one point", "Lift the leg slowly.", ["Lift the leg slowly."]),
    ("no mark at all", "Lift the leg slowly", ["Lift the leg slowly"]),
    ("own list with -", "Do this:\n- Lie down. Rest well.\n- Lift the leg.", ["Do this:\n- Lie down. Rest well.\n- Lift the leg."]),
    ("own list with •", "• Lie down now.\n• Lift the leg.", ["• Lie down now.\n• Lift the leg."]),
    ("own list with *", "* Lie down now.\n  * Lift the leg.", ["* Lie down now.\n  * Lift the leg."]),
    ("own list with 1.", "1. Lie down now.\n2. Lift the leg.", ["1. Lie down now.\n2. Lift the leg."]),
    ("own list with 1)", "Do this:\n1) Lie down now.\n2) Lift the leg.", ["Do this:\n1) Lie down now.\n2) Lift the leg."]),
    ("a line that starts with 2.5 is no list", "2.5 kg in each hand. Lift both arms.", ["2.5 kg in each hand.", "Lift both arms."]),
    ("white space around and between", "  Lie on your back.   Lift the leg. ", ["Lie on your back.", "Lift the leg."]),
    ("HTML characters", "Bend <90 degrees & hold it. Keep \"tall\" > slouched.", ["Bend <90 degrees & hold it.", "Keep \"tall\" > slouched."]),
    ("empty", "", []),
    ("white space only", " \n ", []),
]


@pytest.mark.parametrize("text, points", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
def test_the_rule(text: str, points: list[str]) -> None:
    assert instruction_points(text) == points
    assert " ".join(points).split() == text.split()  # no word lost, added or moved


def test_no_text() -> None:
    assert instruction_points(None) == []


@pytest.mark.asyncio
async def test_every_library_exercise_keeps_its_words() -> None:
    """On a freshly migrated database: the normal test database has no library."""
    admin_dsn, name, url, dsn = await _make_db(_source())
    try:
        _alembic(url, "upgrade", "head")
        conn = await asyncpg.connect(dsn)
        try:
            texts = [r[0] for r in await conn.fetch("SELECT description FROM exercises WHERE clinic_id IS NULL")]
        finally:
            await conn.close()
    finally:
        await _drop_db(admin_dsn, name)
    assert len(texts) >= 3429
    for text in texts:
        assert " ".join(instruction_points(text)).split() == (text or "").split()


# ------------------------------------------------------------------ on the PDF


def _html(lang: str = "en", **over) -> str:
    row = dict(title="Bridge", body_part="Hip", instructions="Lift the hips. Lower them slowly.", sets=3, reps=10,
               hold=0, frequency="Daily", note=None, image_url=None)
    return build_prescription_html(RxDoc(
        rx_id="1" * 32, clinic_name="Grove", physio_name="Asha", patient_name="Priya", patient_phone=None,
        patient_dob=None, prescribed_on=None, physio_notes=None, items=[RxItem(**{**row, **over})], lang=lang))


def test_two_points_print_as_a_list_library_and_clinic() -> None:
    for over in ({}, {"part_as_written": True}):
        page = _html(**over)
        assert '<ul class="ex-instr"><li>Lift the hips.</li><li>Lower them slowly.</li></ul>' in page
        assert '<p class="ex-instr"' not in page and "ul.ex-instr {" in page


@pytest.mark.parametrize("text", ["Lift the hips.", "Lift the hips. Hold.", "- Lift the hips.\n- Lower them slowly."])
def test_one_point_or_an_own_list_prints_as_before_without_the_list_css(text: str) -> None:
    page = _html(instructions=text)
    assert f'<p class="ex-instr">{text}</p>' in page and "ul.ex-instr" not in page


def test_no_instructions_print_nothing() -> None:
    page = _html(instructions="")
    assert 'class="ex-instr"' not in page and "ul.ex-instr" not in page


def test_every_point_is_escaped() -> None:
    page = _html(instructions="Bend <b>slowly</b> & hold it. Keep <i>tall</i> now.")
    assert "<li>Bend &lt;b&gt;slowly&lt;/b&gt; &amp; hold it.</li><li>Keep &lt;i&gt;tall&lt;/i&gt; now.</li>" in page


def test_direction_in_an_urdu_pdf() -> None:
    assert '<ul class="ex-instr" dir="ltr"><li>Lift the hips.</li>' in _html("ur")
    page = _html("ur", translated_title="پل", translated_instructions="کولہے اٹھائیں۔ آہستہ نیچے لائیں۔")
    assert '<ul class="ex-instr"><li>کولہے اٹھائیں۔</li><li>آہستہ نیچے لائیں۔</li></ul>' in page
