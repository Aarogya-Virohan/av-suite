"""LANG-2b: the labels of the Rx and posture PDFs, mixed-direction text, digits, WhatsApp text.

No database: the PDFs are built from sample data. A language that lacks a key falls back to
English for that key only, and every number stays in digits 0-9 in every language.
"""

from __future__ import annotations

import html as htmllib
import json
import re
import uuid
from pathlib import Path
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from app import i18n
from app.services import pdf_text
from app.services.pdf_text import ascii_digits, bdi, block_dir, isolate, label, label_html, text_direction
from app.services.posture import pdf_service
from app.services.posture.classifier import SEVERITY_LABELS
from app.services.posture.signature_svg import render_signature_svg
from app.services.prescription_pdf import RxDoc, RxItem, build_prescription_html
from app.services.prescription_service import _build_prescription_message, patient_language

LOCALES_DIR = Path(__file__).resolve().parent.parent / "app" / "i18n" / "locales"
RTL = ("ur", "ar")


def _codes() -> list[str]:
    return sorted(p.name for p in LOCALES_DIR.iterdir() if (p / "pdf.json").exists())


ALL = _codes()


def _rx(lang: str, name: str = "Priya Sharma", title: str = "Chin tucks") -> RxDoc:
    return RxDoc(
        rx_id=str(uuid.uuid4()),
        clinic_name="Grove Physio",
        physio_name="Asha Rao",
        patient_name=name,
        patient_phone="9876543210",
        patient_dob=date(1990, 10, 21),
        prescribed_on=datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc),
        physio_notes="Go slow",
        items=[RxItem(title, "Neck", "Sit tall", 3, 10, 5, "Daily", "Relax", None, rx_mode="PATIENT")],
        lang=lang,
    )


def _report() -> dict:
    ms = [
        {"paramId": "a", "label": "Head tilt", "value": 12.4, "unit": "°", "severity": "mild",
         "severityLabel": SEVERITY_LABELS["mild"], "sideLabel": None}
    ]
    view = {"measurements": ms, "interpretation": "Head ahead of shoulders.", "captureSource": "camera"}
    return {
        "patient": {"name": "Priya", "age": 36, "gender": "Female", "caseRef": "SPC-000007",
                    "assessmentDate": "2026-12-19", "clinician": "Dr Asha Rao", "heightCm": 165},
        "reportId": "PT-20261219-ABCD1234",
        "analysisVersion": "2026-11-21.1",
        "views": {"side": view, "front": view, "back": view},
        "signature": {"regions": [{"label": "Neck", "worst": "mild",
                                   "parameters": [{"label": "Head tilt", "severity": "mild"}]}]},
    }


# label ---------------------------------------------------------------------------------------


def test_label_fills_placeholders_and_falls_back_to_english_per_key():
    assert label("rx.holdSeconds", "en", seconds=5) == "5 s"
    assert label("rx.holdSeconds", "xx", seconds=5) == "5 s"  # unknown language: English
    assert "{" not in label("rx.holdSeconds", "hi", seconds=30)
    assert "30" in label("rx.holdSeconds", "hi", seconds=30)


def test_label_keeps_a_missing_value_visible_not_blank():
    assert label("rx.holdSeconds", "en") == "{seconds} s"


def test_label_html_escapes_the_template_and_keeps_the_inserted_html():
    out = label_html("rx.safety.1", "en", patient="<bdi>A</bdi>")
    assert "<bdi>A</bdi>" in out and "<script" not in out
    assert "&lt;" not in out.replace("&lt;bdi&gt;", "")


# direction helpers ---------------------------------------------------------------------------


def test_text_direction_follows_the_first_strong_letter():
    assert text_direction("Priya") == "ltr"
    assert text_direction("12 پریا") == "rtl"
    assert text_direction("123") == "ltr"


def test_bdi_leaves_english_on_an_english_page_untouched_and_isolates_on_rtl():
    assert bdi("Priya <x>", "en") == "Priya &lt;x&gt;"
    assert bdi("19 Dec 2026", "ur", force="ltr") == '<bdi dir="ltr">19 Dec 2026</bdi>'
    assert bdi("پریا", "en") == '<bdi dir="rtl">پریا</bdi>'
    assert bdi("", "ur") == ""


def test_block_dir_only_when_the_paragraph_runs_against_the_page():
    assert block_dir("Sit tall", "en") == ""
    assert block_dir("Sit tall", "ur") == ' dir="ltr"'
    assert block_dir("سیدھے بیٹھیں", "ur") == ""
    assert block_dir("سیدھے بیٹھیں", "en") == ' dir="rtl"'


def test_isolate_wraps_with_unicode_isolates_only_when_needed():
    assert isolate("Asha Rao", "en") == "Asha Rao"
    assert isolate("Asha Rao", "ar") == f"{pdf_text.LRI}Asha Rao{pdf_text.PDI}"


def test_ascii_digits_turns_other_scripts_digits_into_0_9():
    assert ascii_digits("٣٠ ٥ ३०") == "30 5 30"
    assert ascii_digits("5 s") == "5 s"


# the files -----------------------------------------------------------------------------------


@pytest.mark.parametrize("code", ALL)
def test_pdf_json_has_every_english_key_no_blank_and_the_same_placeholders(code):
    en = json.loads((LOCALES_DIR / "en" / "pdf.json").read_text(encoding="utf-8"))
    mine = json.loads((LOCALES_DIR / code / "pdf.json").read_text(encoding="utf-8"))
    assert set(mine) == set(en)
    for key, text in mine.items():
        assert text.strip(), key
        assert re.findall(r"\{\w+\}", text) == re.findall(r"\{\w+\}", en[key]), key
        assert "\ufffd" not in text, key


@pytest.mark.parametrize("code", ALL)
def test_numbers_in_labels_are_ascii_digits(code):
    for area in ("pdf", "whatsapp"):
        data = json.loads((LOCALES_DIR / code / f"{area}.json").read_text(encoding="utf-8"))
        for key, text in data.items():
            assert text == ascii_digits(text), f"{code}/{area}/{key}"


def test_the_english_severity_labels_are_the_ones_the_classifier_stores():
    for key, stored in SEVERITY_LABELS.items():
        assert label(f"pos.sev.{key}", "en") == stored


# the Rx PDF ----------------------------------------------------------------------------------


def test_the_english_rx_html_has_no_bdi_and_the_english_labels():
    html = build_prescription_html(_rx("en"))
    assert "<bdi" not in html
    assert label("rx.title", "en") in html and label("rx.sets", "en") in html


@pytest.mark.parametrize("lang", ALL)
def test_each_language_rx_html_uses_its_own_title_and_hold_unit(lang):
    page = build_prescription_html(_rx(lang))
    assert htmllib.escape(label("rx.title", lang)) in page
    assert label("rx.holdSeconds", lang, seconds=5).replace(" ", "&nbsp;") in page
    assert f'<html lang="{lang}"' in page


@pytest.mark.parametrize("lang", RTL)
def test_rtl_rx_isolates_the_names_and_numbers(lang):
    html = build_prescription_html(_rx(lang))
    assert '<bdi dir="ltr">' in html  # sets, reps, the English title and name
    assert html.count("<bdi") == html.count("</bdi>")


def test_an_unknown_preferred_language_gives_an_english_pdf_and_message():
    assert patient_language(SimpleNamespace(preferred_language="xx")) == "en"
    assert patient_language(SimpleNamespace(preferred_language=None)) == "en"
    assert patient_language(None) == "en"
    assert patient_language(SimpleNamespace(preferred_language="hi")) == "hi"


# the posture PDF -----------------------------------------------------------------------------


def test_the_english_posture_html_has_no_bdi_and_no_signature_overlay():
    html = pdf_service.build_report_html(_report(), None)
    assert "<bdi" not in html
    assert "Biomechanical signature" in html and 'aria-label="Biomechanical signature"' in html
    assert "position:absolute" not in html


@pytest.mark.parametrize("lang", ALL)
def test_each_language_posture_html_uses_its_labels_and_severity(lang):
    html = pdf_service.build_report_html(_report(), None, lang)
    for key in ("pos.title", "pos.sev.mild", "pos.disclaimer.title"):
        assert htmllib.escape(label(key, lang)) in html, key


@pytest.mark.parametrize("lang", [c for c in ALL if c != "en"])
def test_a_non_english_signature_has_html_labels_and_a_legend(lang):
    html = pdf_service.build_report_html(_report(), None, lang)
    assert "position:absolute" in html
    assert label("pos.sev.none", lang) in html  # the legend badge
    assert "<text" in html  # the ring names stay English in the svg (Q4)


@pytest.mark.parametrize("lang", RTL)
def test_rtl_posture_isolates_values_and_the_chart(lang):
    html = pdf_service.build_report_html(_report(), None, lang)
    assert '<bdi dir="ltr">' in html
    assert 'dir="ltr" style="direction:ltr;position:relative;display:inline-block' in html


def test_the_signature_svg_default_is_unchanged_and_the_overlay_moves_the_labels_out():
    sig = _report()["signature"]
    plain = render_signature_svg(sig, 540, 400)
    labels: list = []
    overlay = render_signature_svg(sig, 540, 400, axis_labels=labels)
    assert plain.count("<text") > overlay.count("<text")
    assert labels and all({"x", "y", "text"} <= set(item) for item in labels)


def test_a_missing_severity_falls_back_to_the_stored_label():
    assert pdf_service._severity_text("weird", "Stored text", "hi") == "Stored text"


# WhatsApp text -------------------------------------------------------------------------------


def test_the_english_rx_whatsapp_text_is_unchanged():
    text = _build_prescription_message("Priya", "Grove Physio", "ADP-000003")
    assert text.startswith("Hello Priya") or "Priya" in text.splitlines()[0]
    assert "ADP-000003" in text and "Grove Physio" in text


@pytest.mark.parametrize("lang", ALL)
def test_each_language_rx_whatsapp_text_has_the_name_clinic_and_id(lang):
    text = _build_prescription_message("Priya", "Grove Physio", "ADP-000003", lang)
    assert "Priya" in text and "Grove Physio" in text and "ADP-000003" in text
    assert "{" not in text
