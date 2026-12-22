"""The posture report's stored English names in the patient's language (LANG-3a).

A saved report holds measurement names, side words, region names and the line under each
view as English text. ``translate_report`` returns a translated copy for the PDF, so the
table, the sources section and the chart all read the same name. The stored report is never
changed, English gets the report itself back, and any text not listed here prints as stored.
Grades, values and the basis texts are not touched.
"""

from __future__ import annotations

import copy
from typing import Any

from app import i18n
from app.services.pdf_text import isolate, label
from app.services.posture.reference_ranges import UNDER_REVIEW_RANGE
from app.services.posture.report_builder import summarise_view

# Exact English text -> key in the ``pdf`` text files.
MEASUREMENT_KEYS = {
    "Head Position (ear–shoulder angle)": "pos.measure.headPosition",
    "Forward Trunk Lean": "pos.measure.forwardTrunkLean",
    "Backward Trunk Lean": "pos.measure.backwardTrunkLean",
    "Trunk Lean": "pos.measure.trunkLean",
    "Knee Hyperextension": "pos.measure.kneeHyperextension",
    "Knee Flexion": "pos.measure.kneeFlexion",
    "Knee Sagittal Alignment": "pos.measure.kneeSagittal",
    "Head Lateral Tilt": "pos.measure.headTilt",
    "Pelvic Obliquity": "pos.measure.pelvicObliquity",
    "Left Knee Alignment (Hip-Knee-Ankle)": "pos.measure.leftKnee",
    "Right Knee Alignment (Hip-Knee-Ankle)": "pos.measure.rightKnee",
    "Trunk Lateral Deviation (Posterior)": "pos.measure.trunkLateral",
    "Shoulder Level Asymmetry": "pos.measure.shoulderLevel",
}

SIDE_KEYS = {
    "Tilted to left": "pos.side.tiltedLeft",
    "Tilted to right": "pos.side.tiltedRight",
    "Head anterior to shoulder": "pos.side.headAnterior",
    "Head posterior to shoulder": "pos.side.headPosterior",
    "Shifted to left": "pos.side.shiftedLeft",
    "Shifted to right": "pos.side.shiftedRight",
    "Left shoulder higher": "pos.side.shoulderLeftHigher",
    "Right shoulder higher": "pos.side.shoulderRightHigher",
    "Left ear higher": "pos.side.earLeftHigher",
    "Right ear higher": "pos.side.earRightHigher",
    "Left hip higher": "pos.side.hipLeftHigher",
    "Right hip higher": "pos.side.hipRightHigher",
    "Knock-knee": "pos.side.knockKnee",
    "Bow-leg": "pos.side.bowLeg",
}

REGION_KEYS = {
    "Head & Neck": "pos.regionName.headNeck",
    "Shoulders": "pos.regionName.shoulders",
    "Thoracic": "pos.regionName.thoracic",
    "Trunk": "pos.regionName.trunk",
    "Pelvis": "pos.regionName.pelvis",
    "Knees": "pos.regionName.knees",
}


def _name(value: Any, keys: dict[str, str], lang: str | None) -> Any:
    """``value`` in ``lang`` when it is one of the listed English texts, else as stored."""
    if isinstance(value, str) and value in keys:
        return label(keys[value], lang)
    return value


def range_text(text: str, lang: str | None) -> str:
    """A Normal range cell in ``lang``. Only the stored words for a band under review are
    text; a range with numbers prints as it is."""
    if text == UNDER_REVIEW_RANGE and i18n.pick_language(lang) != i18n.DEFAULT_LANGUAGE:
        return label("pos.range.review", lang)
    return text


def summary_text(measurements: list[dict[str, Any]], lang: str | None) -> str:
    """``summarise_view`` in ``lang``: the same sentences in the same order, built from the
    names the rows carry. A test keeps the English result equal to ``summarise_view``."""

    def names(*severities: str) -> str:
        return label("pos.sum.separator", lang).join(
            isolate(m["label"], lang) for m in measurements if m.get("severity") in severities
        )

    major = names("moderate", "severe")
    mild = names("mild")
    unmeasured = [m for m in measurements if m.get("severity") in ("insufficient_data", "not_available")]
    review = names("under_review")
    graded = len(measurements) - len(unmeasured) - sum(m.get("severity") == "under_review" for m in measurements)

    parts: list[str] = []
    if major:
        parts.append(label("pos.sum.major", lang, names=major))
    elif mild:
        parts.append(label("pos.sum.noMajor", lang))
    if mild:
        parts.append(label("pos.sum.mild", lang, names=mild))
    if not major and not mild:
        if graded > 0:
            parts.append(label("pos.sum.allGraded" if review else "pos.sum.allMeasured", lang))
        elif not review:
            parts.append(label("pos.sum.noneMeasured", lang))
    if review:
        parts.append(label("pos.sum.review", lang, names=review))
    if unmeasured and len(unmeasured) < len(measurements):
        parts.append(label("pos.sum.notMeasured", lang, names=names("insufficient_data", "not_available")))
    return " ".join(parts)


def _translate_view(view: dict[str, Any], lang: str | None) -> None:
    rows = view.get("measurements") or []
    # The line under the view is rebuilt only when it is exactly what the tool wrote from
    # these rows; any other text is somebody's own wording and is kept.
    rebuild = (
        bool(view.get("interpretation"))
        and all(isinstance(m, dict) and isinstance(m.get("label"), str) for m in rows)
        and view["interpretation"] == summarise_view(rows)
    )
    for row in rows:
        row_names = (("label", MEASUREMENT_KEYS), ("sideLabel", SIDE_KEYS))
        for field, keys in row_names:
            if field in row:
                row[field] = _name(row[field], keys, lang)
    if rebuild:
        view["interpretation"] = summary_text(rows, lang)


def translate_report(report: dict, lang: str | None) -> dict:
    """``report`` for a PDF in ``lang``: itself for English, a translated copy otherwise."""
    if i18n.pick_language(lang) == i18n.DEFAULT_LANGUAGE:
        return report
    out = copy.deepcopy(report)

    for view in (out.get("views") or {}).values():
        if isinstance(view, dict):
            _translate_view(view, lang)

    for region in (out.get("signature") or {}).get("regions") or []:
        if "label" in region:
            region["label"] = _name(region["label"], REGION_KEYS, lang)
        for param in region.get("parameters") or []:
            if isinstance(param, dict) and "label" in param:
                param["label"] = _name(param["label"], MEASUREMENT_KEYS, lang)

    return out
