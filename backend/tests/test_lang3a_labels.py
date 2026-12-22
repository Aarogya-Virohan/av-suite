"""LANG-3a: the remaining fixed English texts of the Rx and posture PDFs in the patient's language.

No database. English output must stay exactly as it was; a list of the English markup is
written out here so a change to it fails.
"""

from __future__ import annotations

import copy
import html
import itertools
import re
from datetime import date
from pathlib import Path

import pytest

from app.api.v1 import posture as api
from app.services.pdf_text import LRI, PDI, label
from app.services.posture import pdf_service, report_language
from app.services.posture.classifier import BANDS_UNDER_REVIEW
from app.services.posture.reference_ranges import LABELS as REF_LABELS
from app.services.posture.reference_ranges import UNDER_REVIEW_RANGE
from app.services.posture.report_builder import SIDE_WORDING, measurement, summarise_view
from app.services.posture.signature import REGIONS, build_signature
from app.services.prescription_pdf import FREQUENCY_KEYS, build_prescription_html, display_date
from app.services.report_letterhead import (
    ClinicBrand,
    PatientBox,
    age_sex_text,
    clinical_footer_html,
    clinical_page_css,
    patient_box_html,
)
from tests.test_pdf_labels import ALL, RTL, _rx

OTHER = [c for c in ALL if c != "en"]
REPO = Path(__file__).resolve().parents[2]
DOSAGE_FIELDS = REPO / "frontend/exercise-library/src/components/prescription/DosageFields.tsx"

MEASUREMENTS = [
    REF_LABELS["PT-L01"], "Forward Trunk Lean", "Backward Trunk Lean", "Trunk Lean",
    "Knee Hyperextension", "Knee Flexion", api.KNEE_SAGITTAL_LABEL, "Head Lateral Tilt",
    "Pelvic Obliquity", "Left Knee Alignment (Hip-Knee-Ankle)",
    "Right Knee Alignment (Hip-Knee-Ankle)", api.P01_LABEL, api.P02_LABEL,
]
SIDES = sorted({text for words in SIDE_WORDING.values() for text in words.values()})


# English is unchanged ------------------------------------------------------------------------

ENGLISH_BOX = (
    '<table class="patient-box">'
    '<tr><td><span class="k">Patient name</span><span class="v name">A B</span></td>'
    '<td><span class="k">Patient ID</span><span class="v">&ndash;</span></td></tr>'
    '<tr><td><span class="k">Age / Sex</span><span class="v">36 Y / Female</span></td>'
    '<td><span class="k">Date</span><span class="v">21 Dec 2026</span></td></tr>'
    '<tr><td><span class="k">Treating therapist</span><span class="v">&ndash;</span></td>'
    '<td><span class="k">Report No.</span><span class="v">X-1</span></td></tr></table>'
)


@pytest.mark.parametrize("lang", [None, "en", "xx"])
def test_english_letterhead_is_exactly_as_before(lang):
    box = PatientBox(name="A B", age_sex=age_sex_text(36, "female", lang), date="21 Dec 2026", report_no="X-1")
    assert patient_box_html(box, lang=lang) == ENGLISH_BOX
    foot = clinical_footer_html(ClinicBrand(name="G"), "X-1", lang=lang)
    assert '<p class="reportno">Report No. <b>X-1</b></p>' in foot and "<bdi" not in foot
    css = clinical_page_css(ClinicBrand(name="G"), lang=lang)
    assert '.cl-bottom .pages::after { content: "Page " counter(page) " of " counter(pages); }' in css


@pytest.mark.parametrize(
    "age,sex,shown",
    [(36, "Female", "36 Y / Female"), (0, "MALE", "0 Y / Male"), (None, "other", "Other"),
     (5, None, "5 Y"), (None, " non-binary ", "Non-binary"), (-1, "", "")],
)
def test_english_age_sex_text(age, sex, shown):
    assert age_sex_text(age, sex) == shown
    assert age_sex_text(age, sex, "en") == shown


def test_english_dates_keep_the_month_name():
    assert display_date(date(2026, 12, 1)) == "1 Dec 2026"
    assert display_date(date(2026, 12, 1), "en") == "1 Dec 2026"
    assert pdf_service._display_date("2026-12-01") == "1 Dec 2026"


@pytest.mark.parametrize("stored", ["Daily", "daily ", "TWICE DAILY", "4 times a week"])
def test_english_rx_prints_the_stored_frequency(stored):
    doc = _rx("en")
    doc.items[0].frequency = stored
    assert f"<td>{stored}</td></tr></table>" in build_prescription_html(doc)


# every language has the new texts -------------------------------------------------------------


@pytest.mark.parametrize("lang", OTHER)
def test_patient_box_footer_and_page_count_in_each_language(lang):
    page = build_prescription_html(_rx(lang))
    for key in ("patientName", "patientId", "ageSex", "date", "therapist", "reportNo"):
        assert f'<span class="k">{html.escape(label(f"doc.{key}", lang))}</span>' in page or key == "reportNo"
    assert html.escape(label("doc.reportNo", lang)) in page
    assert html.escape(label("doc.ageYears", lang, age=36)) in age_sex_text(36, "female", lang)
    assert age_sex_text(None, "female", lang) == label("doc.sex.female", lang)
    assert "19/12/2026" in page and "19 Dec 2026" not in page
    css = clinical_page_css(ClinicBrand(), lang=lang)
    content = re.search(r"\.pages::after \{ content: (.*?); [^\n]*\}", css).group(1)
    words = [w for w in re.split(r"\{page\}|\{pages\}", label("doc.pageOf", lang)) if w]
    assert all(f'"{word}"' in content for word in words)
    assert content.count("counter(page)") == 1 and content.count("counter(pages)") == 1


def test_css_text_cannot_close_the_string_or_the_style_block():
    from app.services.report_letterhead import _css_string

    out = _css_string('a"b\\c</style>\n')
    assert out == '"a\\22 b\\5C c\\3C /style>\\A "'


def test_every_library_frequency_has_a_translation():
    source = DOSAGE_FIELDS.read_text(encoding="utf-8")
    listed = re.search(r"const FREQUENCIES = \[(.*?)\];", source, re.DOTALL).group(1)
    options = re.findall(r'"([^"]+)"', listed)
    assert options
    for option in options:
        key = FREQUENCY_KEYS[option.lower()]
        assert label(key, "en") == option
        for lang in OTHER:
            assert label(key, lang) != option, (lang, option)


@pytest.mark.parametrize("lang", OTHER)
def test_frequency_is_translated_and_free_text_is_kept(lang):
    doc = _rx(lang)
    doc.items[0].frequency = "  twice DAILY "
    page = build_prescription_html(doc)
    assert html.escape(label("rx.freq.twiceDaily", lang)) in page
    assert doc.items[0].frequency == "  twice DAILY "
    doc.items[0].frequency = "4 <times> a week"
    assert "4 &lt;times&gt; a week" in build_prescription_html(doc)


def test_maps_cover_every_name_the_tool_writes():
    assert set(MEASUREMENTS) == set(report_language.MEASUREMENT_KEYS)
    assert set(SIDES) == set(report_language.SIDE_KEYS)
    assert {name for _, name in REGIONS} == set(report_language.REGION_KEYS)
    for mapping in (report_language.MEASUREMENT_KEYS, report_language.SIDE_KEYS, report_language.REGION_KEYS):
        for english, key in mapping.items():
            assert label(key, "en") == english


@pytest.mark.parametrize("lang", RTL)
def test_rtl_report_number_line_runs_right_to_left(lang):
    foot = clinical_footer_html(ClinicBrand(name="G"), "GRP-RX-000014", lang=lang)
    text = html.escape(label("doc.reportNo", lang))
    assert f'<p class="reportno"><bdi dir="rtl">{text} <b><bdi dir="ltr">GRP-RX-000014</bdi></b></bdi></p>' in foot
    assert f"{LRI}21/12/2026{PDI}" in build_prescription_html(_dated(lang))


def _dated(lang):
    from datetime import datetime, timezone

    doc = _rx(lang)
    doc.prescribed_on = datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc)
    return doc


# the posture report ---------------------------------------------------------------------------


def _report() -> dict:
    rows = [
        measurement("PT-L01", REF_LABELS["PT-L01"], 48.2, "°", "moderate", side="anterior"),
        measurement("PT-L05", "Forward Trunk Lean", 6.8, "°", "mild"),
        measurement("PT-A01", "Head Lateral Tilt", 1.0, "°", "none", side="right"),
        measurement("PT-P02", "Shoulder Level Asymmetry", 9.0, "mm", "severe", side="left"),
    ]
    views = {
        name: {"measurements": copy.deepcopy(rows), "interpretation": summarise_view(rows), "captureSource": "camera"}
        for name in ("side", "front", "back")
    }
    return {
        "patient": {"name": "Priya", "age": 36, "gender": "Female", "assessmentDate": "2026-12-21", "clinician": "Asha"},
        "reportNumber": "GRP-POS-000003",
        "views": views,
        "signature": build_signature(views),
    }


def test_the_english_report_is_the_same_object_and_html():
    report = _report()
    assert report_language.translate_report(report, "en") is report
    assert report_language.translate_report(report, None) is report


@pytest.mark.parametrize("lang", OTHER)
def test_translated_copy_names_everything_and_leaves_the_input_alone(lang):
    report = _report()
    before = copy.deepcopy(report)
    out = report_language.translate_report(report, lang)
    assert report == before
    row = out["views"]["side"]["measurements"][0]
    assert row["label"] == label("pos.measure.headPosition", lang)
    assert row["sideLabel"] == label("pos.side.headAnterior", lang)
    assert [r["label"] for r in out["signature"]["regions"]][0] == label("pos.regionName.headNeck", lang)
    assert out["signature"]["regions"][0]["parameters"][0]["label"] == row["label"]
    assert row["label"] in out["views"]["side"]["interpretation"]
    assert "Moderate or severe" not in out["views"]["side"]["interpretation"]

    page = pdf_service.build_report_html(report, None, lang)
    assert report == before
    # the table and the sources section carry the same name
    assert page.count(html.escape(row["label"])) >= 4
    assert REF_LABELS["PT-L01"] not in page
    assert html.escape(label("pos.side.shoulderLeftHigher", lang)) in page
    assert "21/12/2026" in page and "21 Dec 2026" not in page
    assert html.escape(label("doc.reportNo", lang)) in page


def test_unknown_names_and_a_stored_summary_stay_as_stored():
    report = _report()
    report["views"]["side"]["measurements"][0].update(label="Forward Head (CVA)", sideLabel="Old words")
    report["views"]["side"]["interpretation"] = "Head ahead of shoulders."
    out = report_language.translate_report(report, "hi")["views"]["side"]
    assert out["measurements"][0]["label"] == "Forward Head (CVA)"
    assert out["measurements"][0]["sideLabel"] == "Old words"
    assert out["interpretation"] == "Head ahead of shoulders."


@pytest.mark.parametrize(
    "report",
    [
        {"views": {}},
        {"views": {"side": None, "front": {"measurements": None}}},
        {"views": {"side": {"measurements": [{"severity": "mild"}, {"label": ["x"], "sideLabel": {}}],
                            "interpretation": "kept"}}, "signature": {"regions": [{"parameters": ["x"]}, {}]}},
    ],
)
def test_a_report_with_missing_parts_does_not_fail(report):
    out = report_language.translate_report(report, "hi")
    if "signature" in report:
        assert out["views"]["side"]["interpretation"] == "kept"


def test_the_summary_rebuild_says_what_summarise_view_says():
    grades = ["none", "mild", "moderate", "severe", "insufficient_data", "not_available", "under_review"]
    for size in (0, 1, 2, 3):
        for combo in itertools.product(grades, repeat=size):
            rows = [{"label": f"m{i}", "severity": s} for i, s in enumerate(combo)]
            assert report_language.summary_text(rows, "en") == summarise_view(rows), combo


@pytest.mark.parametrize("lang", OTHER)
def test_the_normal_range_cell_is_translated_only_for_a_band_under_review(lang):
    shown = report_language.range_text(UNDER_REVIEW_RANGE, lang)
    assert shown == label("pos.range.review", lang) != UNDER_REVIEW_RANGE
    assert report_language.range_text("\u2264 10 mm", lang) == "\u2264 10 mm"
    param_id = next(iter(BANDS_UNDER_REVIEW))
    cell = pdf_service._range_html(param_id, lang)
    assert html.escape(shown) in cell
    assert UNDER_REVIEW_RANGE not in cell


@pytest.mark.parametrize("lang", [None, "en"])
def test_english_range_cell_and_columns_are_unchanged(lang):
    assert report_language.range_text(UNDER_REVIEW_RANGE, lang) == UNDER_REVIEW_RANGE
    assert pdf_service._column_css(lang) == ""


@pytest.mark.parametrize("lang", OTHER)
def test_other_languages_widen_the_parameter_column_within_the_same_table(lang):
    css = pdf_service._column_css(lang)
    assert "c-param { width: 43mm; }" in css
    assert "c-finding { width: 35mm; }" in css
    assert css in pdf_service.build_report_html(_report(), None, lang)
