"""The app's own starting note on the prescription PDF prints in the patient's language (EL-D-026)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import i18n
from app.services.pdf_text import label
from app.services.prescription_pdf import RxDoc, RxItem, _esc, build_prescription_html

ENGLISH = label("rx.defaultGuidance", "en")
RX_PARTS = Path(__file__).resolve().parents[2] / "frontend/exercise-library/src/lib/rx-parts.ts"
BLOCK = re.compile(r'<div class="guidance"><p class="strip">.*?</p><p([^>]*)>(.*?)</p></div>', re.S)


def _html(note: str | None, lang: str) -> str:
    item = RxItem(title="Bridge", body_part="Hip", instructions="Lift.", sets=3, reps=10, hold=0,
                  frequency="Daily", note=None, image_url=None)
    return build_prescription_html(RxDoc(
        rx_id="1" * 32, clinic_name="Grove", physio_name="Asha", patient_name="Priya", patient_phone=None,
        patient_dob=None, prescribed_on=None, physio_notes=note, items=[item], lang=lang))


def _guidance(page: str) -> tuple[str, str]:
    """(attributes, text) of the paragraph in the guidance block."""
    found = BLOCK.search(page)
    assert found, "no guidance block"
    return found.group(1), found.group(2)


@pytest.mark.parametrize("lang", ["hi", "ur", "or"])
def test_the_untouched_note_prints_in_the_patients_language(lang: str) -> None:
    page = _html(ENGLISH, lang)
    attributes, text = _guidance(page)
    assert text == _esc(label("rx.defaultGuidance", lang))
    assert _esc(ENGLISH) not in page
    assert "dir=" not in attributes


@pytest.mark.parametrize("lang", ["hi", "ur", "or"])
def test_extra_spaces_and_a_line_break_do_not_stop_the_translation(lang: str) -> None:
    stored = ENGLISH.replace(" ", "  ") + "\n"
    assert _guidance(_html(stored, lang))[1] == _esc(label("rx.defaultGuidance", lang))


@pytest.mark.parametrize("stored", [ENGLISH + " Use ice after.", ENGLISH.replace("acute", "any")])
def test_a_changed_note_prints_as_written(stored: str) -> None:
    attributes, text = _guidance(_html(stored, "ur"))
    assert text == _esc(stored)
    assert attributes == ' dir="ltr"'


@pytest.mark.parametrize("lang", ["en", "hi", "ur"])
def test_no_note_no_guidance_block(lang: str) -> None:
    assert 'class="guidance"' not in _html(None, lang)


@pytest.mark.parametrize("stored", [ENGLISH, "  " + ENGLISH.replace(" ", "  ") + "\n"])
def test_english_prints_the_note_exactly_as_stored(stored: str) -> None:
    assert _guidance(_html(stored, "en"))[1] == _esc(stored)


def test_the_english_note_is_the_one_the_builder_fills_in() -> None:
    if not RX_PARTS.is_file():
        pytest.skip("the frontend is not in this checkout")
    source = RX_PARTS.read_text(encoding="utf-8")
    found = re.search(r'DEFAULT_PHYSIO_NOTES\s*=\s*"([^"]*)"', source)
    assert found and found.group(1) == ENGLISH


def test_the_odia_word_is_split_by_one_non_joiner() -> None:
    text = i18n.texts("or", "pdf")["rx.safety.3"]
    assert text.count("\u200c") == 1
    assert "ଝିମ୍\u200cଝିମ୍" in text
