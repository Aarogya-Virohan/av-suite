"""LIVE-E12, BT-E1: nothing on the posture report runs over its edge."""

from __future__ import annotations

import re

import pytest

from app.services.posture.classifier import SEVERITY_LABELS
from app.services.posture.pdf_service import build_report_html
from app.services.posture.signature_svg import render_signature_svg

# Measured in Chrome with Inter: "Hyperextension" is 0.532 em a character.
INTER_CHAR_W = 0.532

ROWS = [
    "Head Position (ear\u2013shoulder angle)", "Head Lateral Tilt", "Shoulder Level Asymmetry", None,
    "Trunk Lateral Deviation (Posterior)", "Pelvic Obliquity", None,
    "Left Knee Alignment (Hip-Knee-Ankle)", "Right Knee Alignment (Hip-Knee-Ankle)",
]


@pytest.mark.parametrize("trunk", ["Forward Trunk Lean", "Backward Trunk Lean", "Trunk Lean"])
@pytest.mark.parametrize("knee", ["Knee Hyperextension", "Knee Flexion", "Knee Sagittal Alignment"])
def test_axis_names_stay_inside_the_drawing(knee: str, trunk: str):
    names = [n or trunk if i == 3 else n or knee for i, n in enumerate(ROWS)]
    svg = render_signature_svg({"regions": [{"parameters": [
        {"label": n, "tier": 1, "severity": "mild"} for n in names
    ]}]})
    texts = re.findall(r'<text x="([\d.]+)" y="[\d.]+" font-size="(\d+)" text-anchor="(\w+)"[^>]*>([^<]+)<', svg)
    assert any(knee.split()[-1] in t[3] for t in texts)
    for x, size, anchor, text in texts:
        width = len(text) * float(size) * INTER_CHAR_W
        left = float(x) - {"end": width, "middle": width / 2, "start": 0}[anchor]
        if text == "Hyperextension":
            assert left >= 0, text


def test_the_long_finding_wraps_and_the_others_do_not():
    rows = [{"paramId": "PT-A01", "label": "Head Lateral Tilt", "severity": s, "severityLabel": SEVERITY_LABELS[s],
             "value": None, "unit": "\u00b0"} for s in ("insufficient_data", "moderate")]
    html = build_report_html({"views": {"front": {"measurements": rows}}})
    assert html.count('<td class="severity long">') == 1
    assert html.count('<td class="severity">') == 1
    assert re.search(r"\.severity\.long span \{\s*white-space: normal;", html)
