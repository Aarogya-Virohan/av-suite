"""Fonts, language and direction of the patient PDFs (LANG-2a).

No rendering is needed for the coverage checks: every character of every PDF text of every
registry language must have a glyph in one of the fonts the PDF stack can draw with (Inter,
then the bundled Noto files), read with fontTools. A new language or a new label that uses
a letter no bundled font has fails here, in CI, and not as an empty box on a patient's PDF.
"""

from __future__ import annotations

import io
import re
import unicodedata
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont
from pypdf import PdfReader

from app import i18n
from app.services import pdf_fonts
from app.services.brand import BRAND_DIR
from app.services.posture import pdf_service
from app.services.prescription_pdf import RxDoc, RxItem, _render, build_prescription_html

BACKEND = Path(__file__).resolve().parent.parent
PDF_AREA = "pdf"  # the labels of the Rx and posture PDFs (LANG-2b)


def _bundled_files() -> list[Path]:
    """Inter (the brand face) and every Noto file of the manifest."""
    files = [BRAND_DIR / "fonts" / "inter-latin-400-normal.woff"]
    missing = []
    for _family, names in pdf_fonts.FONT_FILES:
        for name in names:
            found = pdf_fonts.font_path(name)
            if found is None:
                missing.append(name)
            else:
                files.append(found)
    assert not missing, (
        f"Noto files not found: {missing}. Install fonts-noto-core "
        f"(searched {[str(d) for d in pdf_fonts.font_dirs()]})."
    )
    return files


def _covered_codepoints() -> set[int]:
    covered: set[int] = set()
    for path in _bundled_files():
        font = TTFont(str(path), lazy=True)
        covered.update(font.getBestCmap())
        font.close()
    return covered


def _needs_glyph(ch: str) -> bool:
    """Spaces, control and format characters (joiners, direction marks) need no glyph of their own."""
    return unicodedata.category(ch) not in {"Zs", "Zl", "Zp", "Cc", "Cf"}


def missing_characters(text: str, covered: set[int]) -> set[str]:
    return {ch for ch in text if _needs_glyph(ch) and ord(ch) not in covered}


def _pdf_strings() -> list[tuple[str, str, str]]:
    """(language, where, text) for every string that can reach a PDF."""
    found: list[tuple[str, str, str]] = []
    for entry in i18n.all_languages():
        code = entry["code"]
        found.append((code, "registry name", entry["name"]))
        if PDF_AREA in i18n.areas():
            for key, text in (i18n.texts(code, PDF_AREA) or {}).items():
                found.append((code, f"{PDF_AREA}.json:{key}", text))
    return found


def test_every_bundled_font_file_is_present():
    assert _bundled_files()


def test_every_pdf_character_of_every_language_has_a_bundled_glyph():
    covered = _covered_codepoints()
    problems = []
    for code, where, text in _pdf_strings():
        gone = missing_characters(text, covered)
        if gone:
            problems.append(f"{code} {where}: {sorted(f'U+{ord(c):04X} {c}' for c in gone)}")
    assert not problems, "\n".join(problems)


def test_digits_and_the_signs_of_a_dose_line_are_covered():
    covered = _covered_codepoints()
    assert not missing_characters("0123456789 +-./:()%°×–—·₹", covered)


def test_the_check_notices_a_letter_no_bundled_font_has():
    covered = _covered_codepoints()
    assert missing_characters("漢", covered) == {"漢"}
    assert missing_characters("ᚠ", covered) == {"ᚠ"}


def test_each_registry_script_has_a_font():
    """One face per script, chosen by the language's own name written in it."""
    covered = _covered_codepoints()
    for entry in i18n.all_languages():
        assert not missing_characters(entry["name"], covered), entry["code"]


def test_the_dockerfile_copies_exactly_the_manifest():
    dockerfile = (BACKEND / "Dockerfile").read_text(encoding="utf-8")
    listed = set(re.findall(r"\b(Noto[A-Za-z]+-(?:Regular|Bold)\.ttf)\b", dockerfile))
    manifest = {name for _family, names in pdf_fonts.FONT_FILES for name in names}
    assert listed == manifest


def test_the_stack_names_every_manifest_family_once():
    families = [family for family, _ in pdf_fonts.FONT_FILES]
    assert len(set(families)) == len(families)
    assert pdf_fonts.FONT_STACK.startswith("'Inter', ")
    assert all(f"'{family}'" in pdf_fonts.FONT_STACK for family in families)


# ---------------------------------------------------------------- css and html


def test_with_script_fonts_adds_the_noto_faces_before_the_generic_family():
    css = "p { font-family: 'Inter', 'Helvetica Neue', Helvetica, Arial, sans-serif; } h { font-family: 'Plus Jakarta Sans', 'Inter', sans-serif }"
    out = pdf_fonts.with_script_fonts(css)
    assert out.count("'Noto Sans Devanagari'") == 2
    assert "Arial, 'Noto Sans'" in out
    assert "'Plus Jakarta Sans', 'Inter', 'Noto Sans'" in out
    assert out.count("sans-serif") == 2
    assert pdf_fonts.with_script_fonts(out) == out  # applying it twice changes nothing


def test_with_script_fonts_leaves_other_families_and_text_alone():
    css = "i { font-family: 'Liberation Serif', serif; } /* font-family text in a comment */"
    assert pdf_fonts.with_script_fonts(css) == css


@pytest.mark.parametrize(
    "code,direction",
    [("en", "ltr"), ("hi", "ltr"), ("ta", "ltr"), ("ml", "ltr"), ("ur", "rtl"), ("ar", "rtl"), ("zz", "ltr"), (None, "ltr")],
)
def test_direction_comes_from_the_registry(code, direction):
    assert i18n.direction(code) == direction


def test_html_open_tag_uses_the_registry_and_falls_back_to_english():
    assert pdf_fonts.html_open_tag("ur") == '<html lang="ur" dir="rtl">'
    assert pdf_fonts.html_open_tag("ar-SA") == '<html lang="ar" dir="rtl">'
    assert pdf_fonts.html_open_tag("hi") == '<html lang="hi" dir="ltr">'
    assert pdf_fonts.html_open_tag("xx") == '<html lang="en" dir="ltr">'
    assert pdf_fonts.html_open_tag(None) == '<html lang="en" dir="ltr">'


def _rx(lang: str, title: str) -> RxDoc:
    return RxDoc(
        rx_id=str(uuid.uuid4()),
        clinic_name="Grove Physio",
        physio_name="Asha Rao",
        patient_name="Priya Sharma",
        patient_phone="9876543210",
        patient_dob=date(1990, 10, 21),
        prescribed_on=datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc),
        physio_notes=None,
        items=[RxItem(title, "Neck", "Sit tall", 3, 10, 5, "Daily", None, None)],
        lang=lang,
    )


def _pdf_font_names(pdf: bytes) -> str:
    names: set[str] = set()
    for page in PdfReader(io.BytesIO(pdf)).pages:
        fonts = (page.get("/Resources") or {}).get("/Font") or {}
        for ref in fonts.values():
            names.add(str(ref.get_object().get("/BaseFont")))
    return " ".join(sorted(names))


def test_rx_html_carries_lang_and_dir_and_the_noto_stack():
    english = build_prescription_html(_rx("en", "Chin tucks"))
    urdu = build_prescription_html(_rx("ur", "ٹھوڑی اندر کرنا"))
    assert '<html lang="en" dir="ltr">' in english
    assert '<html lang="ur" dir="rtl">' in urdu
    assert "'Noto Sans Arabic'" in urdu
    assert "margin-inline-end" in urdu and "border-inline-start: 0.8mm solid" in urdu


@pytest.mark.parametrize(
    "lang,title,family",
    [
        ("hi", "ठुड्डी अंदर करना", "NotoSansDevanagari"),
        ("ta", "கன்னம் உள்ளிழுத்தல்", "NotoSansTamil"),
        ("ml", "താടി ഉള്ളിലേക്ക്", "NotoSansMalayalam"),
        ("ur", "ٹھوڑی اندر کرنا", "NotoSansArabic"),
        ("ar", "سحب الذقن للداخل", "NotoSansArabic"),
        ("bn", "চিবুক ভিতরে টানা", "NotoSansBengali"),
        ("gu", "દાઢી અંદર લેવી", "NotoSansGujarati"),
        ("te", "గడ్డం లోపలికి", "NotoSansTelugu"),
        ("kn", "ಗಲ್ಲ ಒಳಗೆ", "NotoSansKannada"),
        ("pa", "ਠੋਡੀ ਅੰਦਰ ਕਰਨਾ", "NotoSansGurmukhi"),
        ("or", "ଚିବୁକ ଭିତରକୁ", "NotoSansOriya"),
    ],
)
def test_a_rx_pdf_in_each_script_embeds_the_right_noto_face(lang, title, family):
    pdf = _render(build_prescription_html(_rx(lang, title)))
    assert family in _pdf_font_names(pdf).replace("-", "")


def test_an_english_rx_pdf_embeds_no_noto_face():
    pdf = _render(build_prescription_html(_rx("en", "Chin tucks")))
    assert "Noto" not in _pdf_font_names(pdf)


def test_posture_html_carries_lang_and_dir_and_logical_properties():
    report = {"patient": {"name": "Priya"}, "reportId": "PT-20261219-ABCD1234", "views": {"side": {"measurements": []}}}
    urdu = pdf_service.build_report_html(report, None, "ur")
    english = pdf_service.build_report_html(report, None)
    assert '<html lang="ur" dir="rtl">' in urdu
    assert '<html lang="en" dir="ltr">' in english
    own_css = urdu.split(".pb-extra", 1)[1].split("</style>")[0]
    assert "padding-right" not in own_css and "margin-right" not in own_css
    assert "text-align: right" not in own_css and "text-align: left" not in own_css
    assert ".cl-band, .cl-footer { direction: ltr; }" in urdu
